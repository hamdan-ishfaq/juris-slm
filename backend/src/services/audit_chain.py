"""Phase 9E — SHA-256 hash chain for immutable audit events."""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from db import AuditEvent

GENESIS_HASH = hashlib.sha256(b"GENESIS").hexdigest()


def _canonical_payload(
    *,
    event_id: uuid.UUID,
    user_id: uuid.UUID,
    org_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    timestamp: datetime,
    details: dict | None,
) -> dict[str, Any]:
    return {
        "id": str(event_id),
        "user_id": str(user_id),
        "org_id": str(org_id) if org_id else None,
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "timestamp": timestamp.isoformat(),
        "details": details or {},
    }


def compute_row_hash(prev_hash: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode()).hexdigest()


async def chain_tail(db: AsyncSession, org_id: uuid.UUID | None) -> tuple[str, datetime | None]:
    """The newest event's hash and time; the genesis hash when there is none."""
    q = select(AuditEvent.row_hash, AuditEvent.timestamp).order_by(AuditEvent.timestamp.desc(), AuditEvent.id.desc()).limit(1)
    if org_id is None:
        q = q.where(AuditEvent.org_id.is_(None))
    else:
        q = q.where(AuditEvent.org_id == org_id)
    row = (await db.execute(q)).first()
    return (row[0] or GENESIS_HASH, row[1]) if row else (GENESIS_HASH, None)


def hash_for_event(event: AuditEvent, prev_hash: str) -> str:
    payload = _canonical_payload(
        event_id=event.id,
        user_id=event.user_id,
        org_id=event.org_id,
        action=event.action,
        resource_type=event.resource_type,
        resource_id=event.resource_id,
        timestamp=event.timestamp,
        details=event.details,
    )
    return compute_row_hash(prev_hash, payload)


async def verify_chain(
    db: AsyncSession,
    *,
    org_id: uuid.UUID | None,
    since: datetime | None = None,
    until: datetime | None = None,
    checkpoint: str | None = None,
) -> dict[str, Any]:
    """Verify hash chain integrity for an org (or global null-org chain).

    The chain alone can't show that its newest events were deleted, or that someone with write access to the database
    recomputed every hash. ``checkpoint`` is a ``chain_tail`` from an earlier check, kept outside this server: it must
    still be in the chain."""
    q = select(AuditEvent).order_by(AuditEvent.timestamp.asc(), AuditEvent.id.asc())
    if org_id is None:
        q = q.where(AuditEvent.org_id.is_(None))
    else:
        q = q.where(AuditEvent.org_id == org_id)
    events = (await db.execute(q)).scalars().all()
    known = checkpoint in (None, GENESIS_HASH) or any(ev.row_hash == checkpoint for ev in events)

    if not events and known:
        return {"valid": True, "events_checked": 0, "org_id": str(org_id) if org_id else None}

    prev = GENESIS_HASH
    checked = 0
    for ev in events:
        in_range = (not since or ev.timestamp >= since) and (not until or ev.timestamp <= until)
        if ev.prev_hash != prev:
            return {
                "valid": False,
                "events_checked": checked,
                "first_invalid_id": str(ev.id),
                "reason": "prev_hash_mismatch",
                "org_id": str(org_id) if org_id else None,
            }
        expected = hash_for_event(ev, prev)
        if ev.row_hash != expected:
            return {
                "valid": False,
                "events_checked": checked,
                "first_invalid_id": str(ev.id),
                "reason": "row_hash_mismatch",
                "org_id": str(org_id) if org_id else None,
            }
        prev = ev.row_hash or prev
        if in_range:
            checked += 1

    if not known:
        return {"valid": False, "events_checked": checked, "reason": "checkpoint_missing",
                "org_id": str(org_id) if org_id else None}

    return {"valid": True, "events_checked": checked, "chain_tail": prev, "org_id": str(org_id) if org_id else None}
