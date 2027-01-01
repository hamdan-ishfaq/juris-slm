"""The database keeps two organisations apart for the app's role, also in queries with no filter (migration 024).

Needs a migrated, disposable PostgreSQL and a disposable Redis. Skipped unless these are set:

    INGEST_TEST_DATABASE_URL=postgresql+asyncpg://juris_app:pw@host:port/db
    INGEST_TEST_OWNER_DATABASE_URL=postgresql+asyncpg://owner:pw@host:port/db
    INGEST_TEST_REDIS_URL=redis://host:port/7

The sign-up test also needs DATABASE_URL and REDIS_URL set to the first and third, before Python starts.
"""
import asyncio
import os
import uuid

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

DATABASE_URL = os.environ.get("INGEST_TEST_DATABASE_URL", "")
OWNER_URL = os.environ.get("INGEST_TEST_OWNER_DATABASE_URL", "")
REDIS_URL = os.environ.get("INGEST_TEST_REDIS_URL", "")
pytestmark = pytest.mark.skipif(
    not (DATABASE_URL and OWNER_URL and REDIS_URL), reason="INGEST_TEST_DATABASE_URL/OWNER_DATABASE_URL not set"
)

from config import settings  # noqa: E402
from services.rls import role_bypasses_rls, set_rls_org_context  # noqa: E402
from services.vector_store import corpus_stats, search_fts, search_similar  # noqa: E402

# Every table holding organisation data. The other tables are shared law and the migration version.
ORG_TABLES = (
    "organizations", "users", "refresh_tokens", "matters", "matter_members", "matter_documents",
    "document_versions", "clause_annotations", "document_descriptions", "graph_nodes", "graph_edges",
    "audit_events", "chat_threads", "chat_messages", "answer_feedback", "corpus_sources", "document_chunks",
)
SHARED_TABLES = {"law_provisions", "law_references", "alembic_version"}
VECTOR = "[" + ",".join(["0.03125"] * 1024) + "]"


def _run(url, *statements, as_org=None, **params):
    """Run statements in one transaction and return the last one's rows."""

    async def run():
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            async with engine.begin() as conn:
                if as_org is not None:
                    await conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(as_org)})
                for statement in statements:
                    result = await conn.execute(text(statement), params)
                return result.mappings().all() if result.returns_rows else result.rowcount
        finally:
            await engine.dispose()

    return asyncio.run(run())


def owner(*statements, **params):
    return _run(OWNER_URL, *statements, **params)


def app(*statements, as_org=None, **params):
    return _run(DATABASE_URL, *statements, as_org=as_org, **params)


def _seed() -> dict:
    """One organisation with a row in every table."""
    ids = {k: uuid.uuid4() for k in ("org", "user", "matter", "doc", "thread", "node_a", "node_b", "source", "corpus")}
    ids["marker"] = f"secret{ids['org'].hex[:10]}"
    p = {**ids, "v": VECTOR, "email": f"{ids['user']}@example.com", "slug": ids["org"].hex}
    for statement in (
        "INSERT INTO organizations (id, name, slug) VALUES (:org, 'rls test', :slug)",
        "INSERT INTO users (id, email, password_hash, role, org_id) VALUES (:user, :email, 'x', 'owner', :org)",
        "INSERT INTO refresh_tokens (id, user_id, token_hash, expires_at) "
        "VALUES (gen_random_uuid(), :user, :marker, now() + interval '1 day')",
        "INSERT INTO matters (id, user_id, org_id, name) VALUES (:matter, :user, :org, :marker)",
        "INSERT INTO matter_members (matter_id, user_id, role) VALUES (:matter, :user, 'owner')",
        "INSERT INTO matter_documents (id, matter_id, org_id, filename, file_path) "
        "VALUES (:doc, :matter, :org, :marker, '/nowhere')",
        "INSERT INTO document_versions (id, document_id, version_number, content_text) "
        "VALUES (gen_random_uuid(), :doc, 1, :marker)",
        "INSERT INTO clause_annotations (id, document_id, clause_id, comment) VALUES (gen_random_uuid(), :doc, '1', :marker)",
        "INSERT INTO document_descriptions (document_id, embedding) VALUES (:doc, CAST(:v AS vector))",
        "INSERT INTO graph_nodes (id, document_id, org_id, name, type) VALUES (:node_a, :doc, :org, :marker, 'Concept')",
        "INSERT INTO graph_nodes (id, document_id, org_id, name, type) VALUES (:node_b, :doc, :org, 'b', 'Concept')",
        "INSERT INTO graph_edges (id, source_node_id, target_node_id, relationship, chunk_index) "
        "VALUES (gen_random_uuid(), :node_a, :node_b, :marker, 0)",
        "INSERT INTO audit_events (id, user_id, org_id, action, resource_type) "
        "VALUES (gen_random_uuid(), :user, :org, :marker, 'test')",
        "INSERT INTO chat_threads (id, user_id, org_id, title) VALUES (:thread, :user, :org, :marker)",
        "INSERT INTO chat_messages (id, thread_id, org_id, role, content) "
        "VALUES (gen_random_uuid(), :thread, :org, 'user', :marker)",
        "INSERT INTO answer_feedback (id, user_id, thread_id, rating) VALUES (gen_random_uuid(), :user, :thread, 'up')",
        "INSERT INTO corpus_sources (id, org_id, slug, title, file_path, document_id) "
        "VALUES (:source, :org, :slug, :marker, '/nowhere', :corpus)",
        "INSERT INTO document_chunks (document_id, chunk_index, content, embedding, metadata) VALUES "
        "(:doc, 0, :marker, CAST(:v AS vector), jsonb_build_object('kind', 'contract', 'org_id', CAST(:org AS uuid))), "
        "(:corpus, 0, :marker, CAST(:v AS vector), jsonb_build_object('kind', 'law', 'org_id', CAST(:org AS uuid)))",
    ):
        owner(statement, **p)
    return ids


@pytest.fixture(scope="module")
def orgs():
    a, b = _seed(), _seed()
    law = uuid.uuid4()
    owner(
        "INSERT INTO document_chunks (document_id, chunk_index, content, embedding, metadata) VALUES "
        "(:d, 0, 'sharedlawtext', CAST(:v AS vector), '{\"kind\": \"law\", \"source\": \"rlstest\"}')",
        d=law, v=VECTOR,
    )
    yield a, b, law
    # Leave no documents behind: the crash-recovery tests share this database and expect to clear them.
    owner("DELETE FROM document_chunks WHERE document_id = :d", d=law)
    for ids in (a, b):
        for statement in (
            "DELETE FROM graph_edges WHERE source_node_id IN (:node_a, :node_b)",
            "DELETE FROM graph_nodes WHERE document_id = :doc",
            "DELETE FROM document_chunks WHERE document_id IN (:doc, :corpus)",
            "DELETE FROM document_descriptions WHERE document_id = :doc",
            "DELETE FROM matter_documents WHERE id = :doc",
        ):
            owner(statement, **ids)


def test_the_app_role_has_no_special_rights(orgs):
    role = app("SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = current_user")[0]
    assert not any(role.values())
    owned = app("SELECT count(*) AS n FROM pg_class WHERE relowner = CAST(current_user AS regrole)")[0]["n"]
    assert owned == 0

    async def bypasses(url):
        engine = create_async_engine(url, poolclass=NullPool)
        async with engine.connect() as conn:
            result = await role_bypasses_rls(conn)
        await engine.dispose()
        return result

    assert asyncio.run(bypasses(DATABASE_URL)) is False
    assert asyncio.run(bypasses(OWNER_URL)) is True


def test_every_table_is_either_protected_or_shared():
    rows = owner("SELECT relname, relrowsecurity FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'")
    assert {r["relname"] for r in rows if r["relrowsecurity"]} == set(ORG_TABLES)
    assert {r["relname"] for r in rows if not r["relrowsecurity"]} == SHARED_TABLES


@pytest.mark.parametrize("table", ORG_TABLES)
def test_a_query_without_a_filter_returns_only_the_callers_rows(orgs, table):
    a, b, _ = orgs
    rows_a = {r["row"] for r in app(f"SELECT CAST(t AS text) AS row FROM {table} t", as_org=a["org"])}
    rows_b = {r["row"] for r in app(f"SELECT CAST(t AS text) AS row FROM {table} t", as_org=b["org"])}
    assert rows_a and rows_b
    # Only shared law rows may appear for both organisations.
    assert all(table == "document_chunks" and "org_id" not in row for row in rows_a & rows_b)
    keys = [str(b[k]) for k in ("org", "user", "matter", "doc", "thread", "node_a", "source", "corpus")] + [b["marker"]]
    assert not [row for row in rows_a if any(key in row for key in keys)]


@pytest.mark.parametrize("table", ORG_TABLES)
def test_without_an_organisation_nothing_is_returned(orgs, table):
    for org in (None, ""):
        rows = app(f"SELECT CAST(t AS text) AS row FROM {table} t", as_org=org)
        # The shared law belongs to no organisation and stays readable.
        assert all(table == "document_chunks" and "org_id" not in r["row"] for r in rows)
        if table == "document_chunks":
            assert any("sharedlawtext" in r["row"] for r in rows)


def test_the_old_bypass_setting_does_nothing(orgs):
    assert app("SELECT set_config('app.bypass_rls', 'on', true)", "SELECT id FROM matters") == []
    assert owner("SELECT policyname FROM pg_policies WHERE qual LIKE '%bypass%' OR with_check LIKE '%bypass%'") == []


def test_functions_for_the_app_return_only_organisation_ids(orgs):
    a, _, _ = orgs
    functions = owner(
        "SELECT proname, pg_get_function_result(oid) AS result, proconfig, "
        "has_function_privilege('public', oid, 'EXECUTE') AS public FROM pg_proc "
        "WHERE pronamespace = 'public'::regnamespace AND prosecdef"
    )
    assert len(functions) == 7
    for f in functions:
        assert f["result"] in ("uuid", "SETOF uuid") and not f["public"], f["proname"]
        assert "search_path=pg_catalog, public, pg_temp" in f["proconfig"]
    assert app("SELECT auth_org_for_user(:u) AS o", u=a["user"])[0]["o"] == a["org"]


def test_another_organisations_rows_cannot_be_written(orgs):
    a, b, law = orgs
    for statement in (
        "UPDATE matters SET name = 'x' WHERE id = :matter",
        "DELETE FROM matter_documents WHERE id = :doc",
        "DELETE FROM document_chunks WHERE document_id = :doc",
        "DELETE FROM chat_messages WHERE thread_id = :thread",
    ):
        assert app(statement, as_org=a["org"], **b) == 0, statement
    for statement in (
        "INSERT INTO matters (id, user_id, org_id, name) VALUES (gen_random_uuid(), :user, :org, 'x')",
        "INSERT INTO chat_messages (id, thread_id, role, content) VALUES (gen_random_uuid(), :thread, 'user', 'x')",
        "INSERT INTO matter_members (matter_id, user_id, role) VALUES (:matter, :user, 'owner')",
        "INSERT INTO document_chunks (document_id, chunk_index, content, metadata) "
        "VALUES (:doc, 9, 'x', jsonb_build_object('org_id', CAST(:org AS uuid)))",
    ):
        with pytest.raises(DBAPIError, match="row-level security"):
            app(statement, as_org=a["org"], **b)
    # Shared law: readable, not writable.
    assert app("DELETE FROM document_chunks WHERE document_id = :d", as_org=a["org"], d=law) == 0
    for org in (a["org"], None):
        with pytest.raises(DBAPIError, match="row-level security"):
            app("INSERT INTO document_chunks (document_id, chunk_index, content, metadata) "
                "VALUES (:d, 1, 'x', '{\"kind\": \"law\"}')", as_org=org, d=law)
    with pytest.raises(DBAPIError, match="permission denied"):
        app("DELETE FROM law_provisions", as_org=a["org"])
    with pytest.raises(DBAPIError, match="permission denied"):
        app("UPDATE audit_events SET action = 'x'", as_org=a["org"])


def _session(fn):
    async def run():
        # One pooled connection, so a value that outlived its transaction would show up.
        engine = create_async_engine(DATABASE_URL, pool_size=1, max_overflow=0)
        try:
            return await fn(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_the_setting_survives_commit_and_does_not_stay_on_the_pooled_connection(orgs):
    a, _, _ = orgs

    async def check(sessions):
        async with sessions() as db:
            await set_rls_org_context(db, a["org"])
            await db.commit()
            after_commit = (await db.execute(text("SELECT name FROM matters"))).scalars().all()
        async with sessions() as db:
            next_user = (await db.execute(text("SELECT name FROM matters"))).scalars().all()
        return after_commit, next_user

    assert _session(check) == ([a["marker"]], [])


def test_vector_and_keyword_search_return_only_the_callers_chunks(orgs):
    a, b, _ = orgs

    async def check(sessions):
        async with sessions() as db:
            await set_rls_org_context(db, a["org"])
            await db.execute(text("SET LOCAL enable_seqscan = off"))
            # No WHERE at all.
            nearest = (await db.execute(
                text("SELECT content FROM document_chunks ORDER BY embedding <=> CAST(:v AS vector) LIMIT 1000"),
                {"v": VECTOR},
            )).scalars().all()
            # Asking for B's document and organisation by name, as a forgotten or wrong filter would.
            forged = dict(org_id=b["org"], accessible_document_ids={b["doc"], b["corpus"]}, top_k=50, user_role="owner")
            vector = await search_similar(db, np.full(1024, 0.03125), include_law_corpus=True, **forged)
            keyword = await search_fts(db, b["marker"], include_law_corpus=True, **forged)
            stats = await corpus_stats(db)
        return nearest, vector, keyword, stats

    nearest, vector, keyword, stats = _session(check)
    assert a["marker"] in nearest and "sharedlawtext" in nearest and b["marker"] not in nearest
    assert not any(b["marker"] in hit["content"] for hit in vector + keyword)
    assert stats["by_source"]["unknown"] == 1  # its own contract chunk, not the other organisation's too


def test_signup_login_refresh_and_matters_work_as_the_app_role(monkeypatch):
    """The paths that run before an organisation is known, through the real routes."""
    if settings.database_url != DATABASE_URL or settings.redis_url != REDIS_URL:
        pytest.skip("DATABASE_URL and REDIS_URL must be the test ones")
    import httpx

    from db import engine
    from main import app as api
    import redis

    from mcp_server import _caller
    from services import dev_master

    redis.from_url(REDIS_URL).flushdb()  # rate limits left by an earlier run

    monkeypatch.setattr(settings, "registration_open", True)
    monkeypatch.setattr(settings, "dev_master_enabled", True)
    monkeypatch.setattr(settings, "dev_master_email", f"master-{uuid.uuid4().hex[:8]}@example.com")
    monkeypatch.setattr(settings, "dev_master_password", "SecureTestPass123!")

    async def flow():
        from db import async_session_factory

        await dev_master.ensure_dev_master_user()
        await dev_master.ensure_dev_master_user()  # and again, as on a restart
        transport = httpx.ASGITransport(app=api)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

            async def register(org_name=None):
                body = {"email": f"{uuid.uuid4().hex}@example.com", "password": "SecureTestPass123!"}
                if org_name:
                    body["org_name"] = org_name
                r = await client.post("/api/v1/auth/register", json=body)
                assert r.status_code == 201, r.text
                assert (await client.post("/api/v1/auth/register", json=body)).status_code == 409
                login = await client.post("/api/v1/auth/login", json={k: body[k] for k in ("email", "password")})
                assert login.status_code == 200, login.text
                refreshed = await client.post(
                    "/api/v1/auth/refresh", json={"refresh_token": login.json()["refresh_token"]}
                )
                assert refreshed.status_code == 200, refreshed.text
                token = refreshed.json()["access_token"]
                return {"Authorization": f"Bearer {token}"}, body["email"], r.json()["user"]

            name = f"Firm {uuid.uuid4().hex[:6]}"
            head_a, email_a, user_a = await register(name)
            head_b, email_b, user_b = await register(name)  # same name: the slug clash is found across organisations
            await register()
            await register()  # the default organisation exists by now
            assert user_a["org_id"] != user_b["org_id"]

            created = await client.post("/api/v1/matters", json={"name": "A only"}, headers=head_a)
            assert created.status_code == 200, created.text
            matter = f"/api/v1/matters/{created.json()['id']}"
            assert (await client.get(matter, headers=head_a)).status_code == 200
            assert (await client.get(matter, headers=head_b)).status_code == 404
            assert (await client.get("/api/v1/matters", headers=head_b)).json() == []
            invite = await client.post("/api/v1/matters", json={"name": "B"}, headers=head_b)
            r = await client.post(
                f"/api/v1/matters/{invite.json()['id']}/members",
                json={"email": email_a, "role": "viewer"}, headers=head_b,
            )
            assert r.status_code == 400, r.text
            audit = await client.get("/api/v1/audit", headers=head_a)
            assert audit.status_code == 200 and audit.json()["total"] >= 1
            assert {e["org_id"] for e in audit.json()["items"]} == {user_a["org_id"]}
            assert (await client.get("/api/v1/audit/verify", headers=head_a)).json()["valid"]
            thread = await client.post("/api/v1/threads", json={"title": "t"}, headers=head_a)
            assert thread.status_code == 200, thread.text
            feedback = {"rating": "up", "thread_id": thread.json()["id"]}
            assert (await client.post("/api/v1/feedback", json=feedback, headers=head_b)).status_code == 404
            assert (await client.post("/api/v1/feedback", json=feedback, headers=head_a)).status_code == 200
            assert (await client.get("/api/v1/corpus/stats", headers=head_a)).status_code == 200
            assert (await client.get("/api/v1/admin/corpus/sources", headers=head_a)).status_code == 200

        monkeypatch.setattr(settings, "mcp_user_email", email_a)
        async with async_session_factory() as db:
            assert str((await _caller(db)).org_id) == user_a["org_id"]
        await engine.dispose()

    asyncio.run(flow())
