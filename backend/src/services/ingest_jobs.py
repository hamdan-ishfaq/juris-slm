"""Who may process a document, and what happens when processing fails or stops.

A worker claims a document in PostgreSQL: one UPDATE that succeeds for only one caller and stores a random claim token
and a lease. A heartbeat thread renews the lease while the worker is alive. The chunks are committed in the same
transaction as `finish`, which matches on the token, so a worker whose claim was taken over writes nothing. When a
worker dies the lease runs out, and the periodic sweep (or a redelivered message) picks the document up again.
"""
from __future__ import annotations

import logging
import os
import threading
import uuid
from dataclasses import dataclass

import httpx
import redis
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from config import settings
from services.rls import SET_ORG_SQL, set_rls_org_context, use_org_of_document

logger = logging.getLogger("jurisguard.worker")

MAX_RETRIES = 3
MAX_ATTEMPTS = 1 + MAX_RETRIES
RETRY_BASE_SECONDS = int(os.environ.get("INGEST_RETRY_BASE_SECONDS", "30"))
LEASE_SECONDS = int(os.environ.get("INGEST_LEASE_SECONDS", "120"))
# How long a "pending" document waits before the sweep queues it again.
PENDING_STALE_SECONDS = int(os.environ.get("INGEST_PENDING_STALE_SECONDS", "900"))
SWEEP_INTERVAL_SECONDS = int(os.environ.get("INGEST_SWEEP_INTERVAL_SECONDS", "300"))

_STOPPED_ERROR = f"Processing stopped {MAX_ATTEMPTS} times without finishing; upload the document again"
# A "processing" row without a lease was left behind by a worker from before leases existed.
_ABANDONED = "ingest_status = 'processing' AND (ingest_lease_until IS NULL OR ingest_lease_until < now())"


class PermanentIngestError(Exception):
    """The document itself is the problem, so another attempt would fail the same way. The message is shown to users."""

    def __init__(self, reason: str, *, ocr_used: bool = False):
        super().__init__(reason)
        self.ocr_used = ocr_used


def retry_delay(attempt: int) -> int:
    return RETRY_BASE_SECONDS * 2 ** max(attempt - 1, 0)


def is_transient(exc: BaseException) -> bool:
    """Whether the same document could succeed later: lost connections, timeouts, lock conflicts, lack of memory."""
    if isinstance(exc, (FileNotFoundError, PermissionError)):
        return False
    if isinstance(exc, (OSError, MemoryError, httpx.TransportError, redis.ConnectionError, redis.TimeoutError)):
        return True
    if isinstance(exc, (OperationalError, InterfaceError)):
        return True
    if isinstance(exc, DBAPIError):
        state = str(getattr(exc.orig, "sqlstate", "") or "")
        return exc.connection_invalidated or state in {"40001", "40P01", "53300"} or state.startswith(("08", "57P"))
    if type(exc).__name__ == "SoftTimeLimitExceeded":
        return True
    return isinstance(exc, RuntimeError) and "out of memory" in str(exc).lower()


@dataclass
class Claim:
    token: uuid.UUID
    org_id: uuid.UUID
    attempt: int


async def claim_document(db: AsyncSession, document_id: uuid.UUID) -> Claim | None:
    """Take the document if nobody else holds it. Commits. Returns None when there is nothing for this worker to do."""
    token = uuid.uuid4()
    if await use_org_of_document(db, document_id) is None:
        return None
    row = (
        await db.execute(
            text(
                f"""
                UPDATE matter_documents
                SET ingest_status = 'processing', ingest_error = NULL, ingest_claim = :token,
                    ingest_lease_until = now() + make_interval(secs => :lease), ingest_attempts = ingest_attempts + 1
                WHERE id = :id AND ingest_attempts < :max AND (ingest_status = 'pending' OR ({_ABANDONED}))
                RETURNING org_id, ingest_attempts
                """  # nosec B608
            ),
            {"id": document_id, "token": token, "lease": LEASE_SECONDS, "max": MAX_ATTEMPTS},
        )
    ).first()
    if row is None:
        # A redelivered message for a document that has used up its attempts.
        await db.execute(
            text(
                f"""
                UPDATE matter_documents SET ingest_status = 'failed', ingest_error = :error, ingest_claim = NULL
                WHERE id = :id AND ingest_attempts >= :max AND (ingest_status = 'pending' OR ({_ABANDONED}))
                """  # nosec B608
            ),
            {"id": document_id, "error": _STOPPED_ERROR, "max": MAX_ATTEMPTS},
        )
    await db.commit()
    return Claim(token, row.org_id, row.ingest_attempts) if row else None


async def finish_document(db: AsyncSession, document_id: uuid.UUID, claim: Claim, *, ocr_used: bool) -> bool:
    """Mark processed if this worker still holds the claim. The caller commits on True and rolls back on False."""
    result = await db.execute(
        text(
            """
            UPDATE matter_documents
            SET ingest_status = 'processed', ingest_error = NULL, ocr_used = :ocr_used,
                ingest_claim = NULL, ingest_lease_until = NULL
            WHERE id = :id AND ingest_claim = :token
            """
        ),
        {"id": document_id, "token": claim.token, "ocr_used": ocr_used},
    )
    return result.rowcount == 1


async def release_document(
    db: AsyncSession, document_id: uuid.UUID, claim: Claim, *, status: str, error: str, ocr_used: bool = False
) -> None:
    """Give up the claim as "pending" (will be retried) or "failed". Does nothing if the claim was taken over. Commits."""
    await set_rls_org_context(db, claim.org_id)
    await db.execute(
        text(
            """
            UPDATE matter_documents
            SET ingest_status = :status, ingest_error = :error, ocr_used = :ocr_used,
                ingest_claim = NULL, ingest_lease_until = NULL, ingest_queued_at = now()
            WHERE id = :id AND ingest_claim = :token
            """
        ),
        {"id": document_id, "token": claim.token, "status": status, "error": error[:500], "ocr_used": ocr_used},
    )
    await db.commit()


async def sweep_documents(db: AsyncSession) -> list[uuid.UUID]:
    """Release abandoned claims, fail documents out of attempts, and return the ids to queue again. Commits."""
    orgs = await db.execute(text("SELECT ingest_orgs_with_work(:stale)"), {"stale": PENDING_STALE_SECONDS})
    ids: list[uuid.UUID] = []
    for org_id in orgs.scalars().all():
        await set_rls_org_context(db, org_id)
        ids += await _sweep_organisation(db)
        await db.commit()
    return ids


async def _sweep_organisation(db: AsyncSession) -> list[uuid.UUID]:
    await db.execute(
        text(
            f"""
            UPDATE matter_documents
            SET ingest_status = 'failed', ingest_error = :error, ingest_claim = NULL, ingest_lease_until = NULL
            WHERE ingest_attempts >= :max AND {_ABANDONED}
            """  # nosec B608
        ),
        {"error": _STOPPED_ERROR, "max": MAX_ATTEMPTS},
    )
    abandoned = await db.execute(
        text(
            f"""
            UPDATE matter_documents
            SET ingest_status = 'pending', ingest_claim = NULL, ingest_lease_until = NULL, ingest_queued_at = 'epoch'  -- due until queued
            WHERE {_ABANDONED}
            RETURNING id
            """  # nosec B608
        )
    )
    ids = list(abandoned.scalars())
    waiting = await db.execute(
        text(
            """
            SELECT id FROM matter_documents
            WHERE ingest_status = 'pending'
              AND COALESCE(ingest_queued_at, uploaded_at) < now() - make_interval(secs => :stale)
            ORDER BY uploaded_at
            """
        ),
        {"stale": PENDING_STALE_SECONDS},
    )
    return ids + [i for i in waiting.scalars() if i not in ids]


async def mark_queued(db: AsyncSession, document_id: uuid.UUID) -> None:
    await use_org_of_document(db, document_id)
    await db.execute(
        text("UPDATE matter_documents SET ingest_queued_at = now() WHERE id = :id AND ingest_status = 'pending'"),
        {"id": document_id},
    )
    await db.commit()


class Heartbeat:
    """Renews a claim's lease from a thread, because parsing and embedding block the worker's event loop."""

    def __init__(self, document_id: uuid.UUID, claim: Claim):
        self._params = {"id": document_id, "token": claim.token, "lease": LEASE_SECONDS}
        self._org_id = str(claim.org_id)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "Heartbeat":
        self._thread.start()
        return self

    def __exit__(self, *exc_info) -> None:
        self._stop.set()
        self._thread.join()

    def _run(self) -> None:
        url = make_url(settings.database_url).set(drivername="postgresql+psycopg")
        engine = create_engine(url, poolclass=NullPool)
        while not self._stop.wait(LEASE_SECONDS / 4):
            try:
                with engine.begin() as conn:
                    conn.execute(SET_ORG_SQL, {"org_id": self._org_id})
                    conn.execute(
                        text(
                            "UPDATE matter_documents SET ingest_lease_until = now() + make_interval(secs => :lease) "
                            "WHERE id = :id AND ingest_claim = :token"
                        ),
                        self._params,
                    )
            except Exception:
                logger.warning("Could not renew the ingest lease for %s", self._params["id"], exc_info=True)
