"""Audit helpers for chat and other routers."""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from db import AuditEvent, User
from services.audit_chain import chain_tail, hash_for_event


async def log_audit(
    db: AsyncSession,
    user: User,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict | None = None,
) -> None:
    """Add one event to the organisation's chain. The caller commits, soon: until then other events wait."""
    event_id = uuid.uuid4()
    # Two writers reading the same last event would both link to it, and verify would report tampering. The lock is
    # held until the transaction ends.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"audit:{user.org_id}"})
    prev, last_at = await chain_tail(db, user.org_id)
    ts = datetime.now(timezone.utc)
    if last_at is not None:
        ts = max(ts, last_at + timedelta(microseconds=1))  # verify reads in time order, so it must match write order
    event = AuditEvent(
        id=event_id,
        user_id=user.id,
        org_id=user.org_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        timestamp=ts,
        details=details or {},
    )
    event.prev_hash = prev
    event.row_hash = hash_for_event(event, prev)
    db.add(event)


def question_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]
