"""Postgres row-level security context (migration 024).

The API and workers log in as `juris_app`, which is subject to the policies: it sees the rows of the organisation named
in `app.org_id`, and the shared law corpus. The setting is transaction-local, so a pooled connection never keeps it. A
session remembers its organisation and sets it again in every new transaction, for example after a commit.

There is no bypass. The few places that must find an organisation before they can set it (login, signup, jobs) call
narrow SECURITY DEFINER functions that return an organisation id and nothing else.
"""
from __future__ import annotations

import uuid

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

_SESSION_KEY = "rls_org_id"
SET_ORG_SQL = text("SELECT set_config('app.org_id', :org_id, true)")


@event.listens_for(Session, "after_begin")
def _apply_org(session, transaction, connection) -> None:
    if session.info.get(_SESSION_KEY):
        connection.execute(SET_ORG_SQL, {"org_id": session.info[_SESSION_KEY]})


async def set_rls_org_context(db: AsyncSession, org_id: uuid.UUID | None) -> None:
    value = str(org_id) if org_id else ""
    db.info[_SESSION_KEY] = value
    await db.execute(SET_ORG_SQL, {"org_id": value})


async def _use_org_from(db: AsyncSession, query: str, value: object) -> uuid.UUID | None:
    org_id = (await db.execute(text(query), {"value": value})).scalar_one_or_none()
    await set_rls_org_context(db, org_id)
    return org_id


async def use_org_of_user(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    return await _use_org_from(db, "SELECT auth_org_for_user(:value)", user_id)


async def use_org_of_email(db: AsyncSession, email: str) -> uuid.UUID | None:
    return await _use_org_from(db, "SELECT auth_org_for_email(:value)", email)


async def use_org_of_refresh_token(db: AsyncSession, token_hash: str) -> uuid.UUID | None:
    return await _use_org_from(db, "SELECT auth_org_for_refresh_token(:value)", token_hash)


async def use_org_of_document(db: AsyncSession, document_id: uuid.UUID) -> uuid.UUID | None:
    return await _use_org_from(db, "SELECT ingest_document_org(:value)", document_id)


async def use_org_of_corpus_source(db: AsyncSession, source_id: uuid.UUID) -> uuid.UUID | None:
    return await _use_org_from(db, "SELECT corpus_source_org(:value)", source_id)


async def org_id_for_email(db: AsyncSession, email: str) -> uuid.UUID | None:
    """The organisation of the account with this email, also another one. Doesn't change the session's organisation."""
    return (await db.execute(text("SELECT auth_org_for_email(:email)"), {"email": email})).scalar_one_or_none()


async def org_id_for_slug(db: AsyncSession, slug: str) -> uuid.UUID | None:
    return (await db.execute(text("SELECT org_id_for_slug(:slug)"), {"slug": slug})).scalar_one_or_none()


async def role_bypasses_rls(db) -> bool:
    """Whether the connected role ignores the policies: a superuser, BYPASSRLS, or the tables' owner."""
    return bool(
        (
            await db.execute(
                text(
                    """
                    SELECT rolsuper OR rolbypassrls OR EXISTS (
                        SELECT 1 FROM pg_class c WHERE c.oid = to_regclass('public.matters')
                        AND pg_has_role(current_user, c.relowner, 'USAGE'))
                    FROM pg_roles WHERE rolname = current_user
                    """
                )
            )
        ).scalar_one()
    )
