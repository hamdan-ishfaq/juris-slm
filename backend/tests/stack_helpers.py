"""A disposable PostgreSQL and Redis under the real app, called in process. No running API and no models needed.

Uses the same variables as test_rls_isolation.py: INGEST_TEST_DATABASE_URL (the app's role),
INGEST_TEST_OWNER_DATABASE_URL (to seed and read back) and INGEST_TEST_REDIS_URL.
"""
import asyncio
import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

DATABASE_URL = os.environ.get("INGEST_TEST_DATABASE_URL", "")
OWNER_URL = os.environ.get("INGEST_TEST_OWNER_DATABASE_URL", "") or DATABASE_URL
REDIS_URL = os.environ.get("INGEST_TEST_REDIS_URL", "")

needs_stack = pytest.mark.skipif(not (DATABASE_URL and REDIS_URL), reason="INGEST_TEST_DATABASE_URL/REDIS_URL not set")


def sql(*statements, **params):
    """Run statements as the owner in one transaction and return the last one's rows."""

    async def run():
        engine = create_async_engine(OWNER_URL, poolclass=NullPool)
        try:
            async with engine.begin() as conn:
                for statement in statements:
                    result = await conn.execute(text(statement), params)
                return result.mappings().all() if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


def use_stack(monkeypatch):
    """Point the app and the worker at the disposable stack. Each request gets its own connection."""
    import db
    import worker
    from config import settings

    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(settings, "database_url", DATABASE_URL)
    monkeypatch.setattr(settings, "redis_url", REDIS_URL)
    for module in (db, worker):
        monkeypatch.setattr(module, "engine", engine)
        monkeypatch.setattr(module, "async_session_factory", sessions)
    return sessions


def new_org() -> uuid.UUID:
    org = uuid.uuid4()
    sql("INSERT INTO organizations (id, name, slug) VALUES (:org, 'stack test', :slug)", org=org, slug=org.hex)
    return org


def new_user(org: uuid.UUID, role: str) -> uuid.UUID:
    user = uuid.uuid4()
    sql(
        "INSERT INTO users (id, email, password_hash, role, org_id) VALUES (:u, :email, 'x', :role, :org)",
        u=user, email=f"{user.hex}@example.com", role=role, org=org,
    )
    return user


def new_matter(org: uuid.UUID, owner: uuid.UUID) -> uuid.UUID:
    matter = uuid.uuid4()
    sql("INSERT INTO matters (id, user_id, org_id, name) VALUES (:m, :u, :org, 'matter')", m=matter, u=owner, org=org)
    sql("INSERT INTO matter_members (matter_id, user_id, role) VALUES (:m, :u, 'owner')", m=matter, u=owner)
    return matter


def add_member(matter: uuid.UUID, user: uuid.UUID, role: str) -> None:
    sql("INSERT INTO matter_members (matter_id, user_id, role) VALUES (:m, :u, :role)", m=matter, u=user, role=role)


def new_document(org, matter, path, *, confidentiality: str = "internal") -> uuid.UUID:
    document = uuid.uuid4()
    sql(
        "INSERT INTO matter_documents (id, matter_id, org_id, filename, file_path, confidentiality, ingest_status) "
        "VALUES (:d, :m, :org, :name, :path, :level, 'processed')",
        d=document, m=matter, org=org, name=path.name, path=str(path), level=confidentiality,
    )
    return document


def auth(user: uuid.UUID) -> dict:
    from auth_utils import create_access_token

    return {"Authorization": f"Bearer {create_access_token(str(user))}"}


def client():
    from fastapi.testclient import TestClient

    from main import app

    return TestClient(app)  # not used as a context manager, so no startup model loading
