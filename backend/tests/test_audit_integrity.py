"""The audit trail: no false alarms, deletions and rewrites show against an outside checkpoint, access changes are in it.

Needs PostgreSQL and Redis, see stack_helpers.
"""
import asyncio
import uuid

import pytest

import stack_helpers as stack

pytestmark = stack.needs_stack


@pytest.fixture
def org(monkeypatch):
    sessions = stack.use_stack(monkeypatch)
    org_id = stack.new_org()
    return {"sessions": sessions, "id": org_id, "owner": stack.new_user(org_id, "owner"), "client": stack.client()}


def _log(org, *actions):
    from db import User
    from services.audit_log import log_audit
    from services.rls import use_org_of_user

    async def one(action):
        async with org["sessions"]() as db:
            await use_org_of_user(db, org["owner"])
            user = await db.get(User, org["owner"])
            await log_audit(db, user, action, "test")
            await asyncio.sleep(0.01)  # a request does other work between writing the event and committing
            await db.commit()

    async def together():
        await asyncio.gather(*(one(a) for a in actions))

    asyncio.run(together())


def _verify(org, **params):
    response = org["client"].get("/api/v1/audit/verify", params=params, headers=stack.auth(org["owner"]))
    assert response.status_code == 200, response.text
    return response.json()


def _events(org, action):
    return stack.sql("SELECT resource_id, details FROM audit_events WHERE org_id = :o AND action = :a",
                     o=org["id"], a=action)


def test_events_written_at_the_same_time_form_one_chain(org):
    _log(org, *[f"a{i}" for i in range(20)])
    forks = stack.sql(
        "SELECT count(*) - count(DISTINCT prev_hash) AS n FROM audit_events WHERE org_id = :o", o=org["id"]
    )[0]["n"]
    result = _verify(org)
    assert forks == 0
    assert result["valid"] is True and result["events_checked"] == 20, result


def test_deleted_newest_events_show_against_a_checkpoint(org):
    for action in ("first", "second", "third"):
        _log(org, action)
    checkpoint = _verify(org)["chain_tail"]
    _log(org, "later")
    assert _verify(org, checkpoint=checkpoint)["valid"] is True  # the chain may grow past a checkpoint

    stack.sql("DELETE FROM audit_events WHERE org_id = :o AND action IN ('third', 'later')", o=org["id"])
    assert _verify(org)["valid"] is True  # what is left is a sound chain: only the checkpoint tells
    result = _verify(org, checkpoint=checkpoint)
    assert result["valid"] is False and result["reason"] == "checkpoint_missing", result

    stack.sql("DELETE FROM audit_events WHERE org_id = :o", o=org["id"])
    assert _verify(org, checkpoint=checkpoint)["valid"] is False


def test_a_recomputed_chain_shows_against_a_checkpoint(org):
    from services.audit_chain import GENESIS_HASH, hash_for_event

    for action in ("opened", "exported", "closed"):
        _log(org, action)
    checkpoint = _verify(org)["chain_tail"]

    async def forge():
        """Someone who owns the database changes an event and recomputes every hash after it."""
        from sqlalchemy import select
        from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
        from sqlalchemy.pool import NullPool

        from db import AuditEvent

        engine = create_async_engine(stack.OWNER_URL, poolclass=NullPool)
        async with async_sessionmaker(engine)() as db:
            events = (await db.execute(
                select(AuditEvent).where(AuditEvent.org_id == org["id"]).order_by(AuditEvent.timestamp)
            )).scalars().all()
            events[1].action = "nothing happened"
            prev = GENESIS_HASH
            for event in events:
                event.prev_hash, event.row_hash = prev, hash_for_event(event, prev)
                prev = event.row_hash
            await db.commit()
        await engine.dispose()

    asyncio.run(forge())
    assert _verify(org)["valid"] is True
    assert _verify(org, checkpoint=checkpoint)["valid"] is False


def test_role_change_is_recorded(org):
    member = stack.new_user(org["id"], "member")
    response = org["client"].put(
        f"/api/v1/admin/users/{member}/role", json={"role": "org_admin"}, headers=stack.auth(org["owner"])
    )
    assert response.status_code == 200, response.text
    events = _events(org, "role_change")
    assert [(e["resource_id"], e["details"]) for e in events] == [(str(member), {"from": "member", "to": "org_admin"})]


@pytest.mark.parametrize("route", ["bulk", "bulk-files"])
def test_bulk_uploads_are_recorded(org, monkeypatch, tmp_path, route):
    import io
    import zipfile

    import worker
    from routers import matters

    monkeypatch.setattr(worker.process_document_task, "delay", lambda _id: None)
    monkeypatch.setattr(matters, "UPLOAD_DIR", tmp_path)
    matter = stack.new_matter(org["id"], org["owner"])
    names = ["a.txt", "b.txt"]
    if route == "bulk":
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as zf:
            for name in names:
                zf.writestr(name, "Clause 1.")
        files = {"archive": ("docs.zip", archive.getvalue(), "application/zip")}
    else:
        files = [("files", (name, b"Clause 1.", "text/plain")) for name in names]
    response = org["client"].post(
        f"/api/v1/matters/{matter}/documents/{route}", files=files, headers=stack.auth(org["owner"])
    )
    assert response.status_code == 200, response.text
    assert sorted(e["details"]["filename"] for e in _events(org, "upload")) == names


def test_a_long_review_does_not_hold_up_other_audit_events(org, monkeypatch):
    """An event keeps the organisation's audit lock until commit, so the review commits after each step."""
    from db import User
    from services.agents import gap_analysis
    from services.agents.contract_review import Review
    from services.rls import use_org_of_user

    async def review(_db, _document_id, *, checklist, user_role, step):
        await step("search_contract", {})
        await asyncio.wait_for(asyncio.to_thread(_log, org, "meanwhile"), timeout=5)  # a colleague, mid-review
        return Review(items=[], calls=0, budget=0, seconds=0.0)

    monkeypatch.setattr(gap_analysis, "review_contract", review)

    async def run():
        async with org["sessions"]() as db:
            await use_org_of_user(db, org["owner"])
            user = await db.get(User, org["owner"])
            await gap_analysis.run_gap_analysis(
                db, matter_id=uuid.uuid4(), document_id=uuid.uuid4(), user=user, commit=db.commit
            )
            await db.commit()

    asyncio.run(run())
    assert _verify(org) == {**_verify(org), "valid": True, "events_checked": 3}
