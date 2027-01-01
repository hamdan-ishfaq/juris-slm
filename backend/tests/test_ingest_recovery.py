"""Document processing survives crashes, duplicates and late workers (services/ingest_jobs.py, worker.py).

Needs a migrated, disposable PostgreSQL and a disposable Redis; embeddings are stubbed. Skipped unless both are set:

    INGEST_TEST_DATABASE_URL=postgresql+asyncpg://juris_app:pw@host:port/db  INGEST_TEST_REDIS_URL=redis://host:port/6

The code under test uses INGEST_TEST_DATABASE_URL, the app's role. Rows are seeded and read back with
INGEST_TEST_OWNER_DATABASE_URL (the same URL when unset), because row-level security hides them from the app's role.
"""
import asyncio
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

DATABASE_URL = os.environ.get("INGEST_TEST_DATABASE_URL", "")
REDIS_URL = os.environ.get("INGEST_TEST_REDIS_URL", "")
OWNER_URL = os.environ.get("INGEST_TEST_OWNER_DATABASE_URL", "") or DATABASE_URL
pytestmark = pytest.mark.skipif(not (DATABASE_URL and REDIS_URL), reason="INGEST_TEST_DATABASE_URL/REDIS_URL not set")

import worker  # noqa: E402
from config import settings  # noqa: E402
from services import ingest_jobs  # noqa: E402

TEXT = "SERVICES AGREEMENT\n\n" + "\n\n".join(
    f"Clause {i}. The supplier shall deliver item {i} within thirty days. " * 8 for i in range(12)
)


def _embed(texts, batch_size=16):
    return np.full((len(texts), 1024), 0.01, dtype=np.float32)


@pytest.fixture(autouse=True)
def stack(monkeypatch):
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(settings, "database_url", DATABASE_URL)
    monkeypatch.setattr(settings, "redis_url", REDIS_URL)
    monkeypatch.setattr(settings, "graph_extraction_enabled", False)
    monkeypatch.setattr(worker, "engine", engine)
    monkeypatch.setattr(worker, "async_session_factory", sessions)
    monkeypatch.setattr(worker, "embed_texts", _embed)
    monkeypatch.setitem(worker.celery_app.conf, "broker_url", REDIS_URL)
    monkeypatch.setitem(worker.celery_app.conf, "result_backend", REDIS_URL)
    import redis

    redis.from_url(REDIS_URL).flushdb()
    # The sweep looks at every document, so each test starts with none.
    _sql("DELETE FROM document_chunks", "DELETE FROM document_descriptions", "DELETE FROM matter_documents")
    yield


def _sql(*statements, **params):
    async def run():
        engine = create_async_engine(OWNER_URL, poolclass=NullPool)
        async with engine.begin() as conn:
            for statement in statements:
                result = await conn.execute(text(statement), params)
            rows = result.mappings().all() if result.returns_rows else []
        await engine.dispose()
        return rows

    return asyncio.run(run())


def _session(fn, *args, **kwargs):
    async def run():
        async with worker.async_session_factory() as db:
            return await fn(db, *args, **kwargs)

    return asyncio.run(run())


def _document(tmp_path: Path, *, name: str = "contract.txt", content: bytes | None = None) -> uuid.UUID:
    path = tmp_path / name
    path.write_bytes(TEXT.encode() if content is None else content)
    doc, org, user, matter = (uuid.uuid4() for _ in range(4))
    _sql("INSERT INTO organizations (id, name) VALUES (:org, 'ingest test')", org=org)
    _sql(
        "INSERT INTO users (id, email, password_hash, role, org_id) VALUES (:user, :email, 'x', 'owner', :org)",
        user=user, email=f"{user}@example.com", org=org,
    )
    _sql("INSERT INTO matters (id, user_id, org_id, name) VALUES (:m, :user, :org, 'm')", m=matter, user=user, org=org)
    _sql(
        "INSERT INTO matter_documents (id, matter_id, org_id, filename, file_path) VALUES (:d, :m, :org, :f, :p)",
        d=doc, m=matter, org=org, f=name, p=str(path),
    )
    return doc


def _row(doc):
    return _sql("SELECT * FROM matter_documents WHERE id = :d", d=doc)[0]


def _chunks(doc):
    rows = _sql("SELECT chunk_index, content FROM document_chunks WHERE document_id = :d ORDER BY chunk_index", d=doc)
    return [(r["chunk_index"], r["content"]) for r in rows]


def _process(doc):
    return asyncio.run(worker._process_document_async(doc))


def _expire_lease(doc):
    _sql("UPDATE matter_documents SET ingest_lease_until = now() - interval '1 second' WHERE id = :d", d=doc)


def test_duplicate_delivery_leaves_the_same_chunks(tmp_path):
    doc = _document(tmp_path)
    assert _process(doc)["status"] == "success"
    first = _chunks(doc)
    assert len(first) > 1
    assert _process(doc)["status"] == "skipped"
    assert _chunks(doc) == first
    assert _row(doc)["ingest_attempts"] == 1


def test_two_workers_cannot_claim_one_document(tmp_path):
    doc = _document(tmp_path)

    async def claim():
        async with worker.async_session_factory() as db:
            return await ingest_jobs.claim_document(db, doc)

    async def both():
        return await asyncio.gather(claim(), claim(), claim())

    assert sum(c is not None for c in asyncio.run(both())) == 1
    assert _process(doc)["status"] == "skipped"
    assert _chunks(doc) == []


def test_a_superseded_worker_cannot_overwrite_the_newer_result(tmp_path):
    doc = _document(tmp_path)
    old = _session(ingest_jobs.claim_document, doc)
    _expire_lease(doc)
    assert _process(doc)["status"] == "success"
    newer = _chunks(doc)

    (tmp_path / "contract.txt").write_text("An older reading of the file. " * 40)
    assert asyncio.run(worker._ingest_claimed_document(doc, old))["status"] == "skipped"
    _session(ingest_jobs.release_document, doc, old, status="failed", error="late")
    assert _chunks(doc) == newer
    assert _row(doc)["ingest_status"] == "processed"


def test_heartbeat_renews_the_lease(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_jobs, "LEASE_SECONDS", 2)
    doc = _document(tmp_path)
    claim = _session(ingest_jobs.claim_document, doc)
    with ingest_jobs.Heartbeat(doc, claim):
        time.sleep(3)  # blocks, as embedding does
        assert _session(ingest_jobs.claim_document, doc) is None


def test_temporary_error_is_retried_and_gives_up_after_three_retries(tmp_path, monkeypatch):
    doc = _document(tmp_path)

    def offline(texts, batch_size=16):
        raise ConnectionError("model server went away")

    monkeypatch.setattr(worker, "embed_texts", offline)
    for attempt in (1, 2, 3):
        with pytest.raises(ConnectionError):
            _process(doc)
        row = _row(doc)
        assert (row["ingest_status"], row["ingest_attempts"], row["ingest_claim"]) == ("pending", attempt, None)
    assert _process(doc)["status"] == "error"
    assert _row(doc)["ingest_status"] == "failed"
    assert "4 attempts" in _row(doc)["ingest_error"]


def test_task_retries_with_growing_waits(tmp_path, monkeypatch):
    doc = _document(tmp_path)
    waits = []

    def offline(texts, batch_size=16):
        raise TimeoutError

    class Retried(Exception):
        pass

    def retry(**kwargs):
        waits.append(kwargs["countdown"])
        return Retried()

    monkeypatch.setattr(worker, "embed_texts", offline)
    monkeypatch.setattr(worker.process_document_task, "retry", retry)
    for n in range(3):
        worker.process_document_task.push_request(retries=n)
        try:
            with pytest.raises(Retried):
                worker.process_document_task.run(str(doc))
        finally:
            worker.process_document_task.pop_request()
    assert waits == [30, 60, 120]


def test_broken_pdf_fails_at_once_with_a_readable_reason(tmp_path):
    doc = _document(tmp_path, name="broken.pdf", content=b"this is not a pdf")
    assert _process(doc)["status"] == "error"
    row = _row(doc)
    assert (row["ingest_status"], row["ingest_attempts"]) == ("failed", 1)
    assert row["ingest_error"].startswith("Could not read this file")


def test_sweep_requeues_stuck_documents_and_fails_exhausted_ones(tmp_path, monkeypatch):
    never_queued, abandoned, exhausted, running, fresh = (_document(tmp_path) for _ in range(5))
    _sql("UPDATE matter_documents SET uploaded_at = now() - interval '1 hour' WHERE id = :d", d=never_queued)
    for doc in (abandoned, exhausted, running):
        _session(ingest_jobs.claim_document, doc)
    _expire_lease(abandoned)
    _expire_lease(exhausted)
    _sql("UPDATE matter_documents SET ingest_attempts = 4 WHERE id = :d", d=exhausted)

    def broker_down(*args):
        raise ConnectionError("redis is down")

    with monkeypatch.context() as patch:
        patch.setattr(worker.process_document_task, "delay", broker_down)
        with pytest.raises(ConnectionError):
            worker.sweep_documents_task.run()

    queued = []
    monkeypatch.setattr(worker.process_document_task, "delay", queued.append)
    assert worker.sweep_documents_task.run() == {"queued": 2}
    assert sorted(queued) == sorted([str(never_queued), str(abandoned)])
    assert _row(exhausted)["ingest_status"] == "failed"
    assert _row(running)["ingest_status"] == "processing"
    assert _row(fresh)["ingest_status"] == "pending"
    assert worker.sweep_documents_task.run() == {"queued": 0}


def _start_worker(**extra):
    env = os.environ | {
        "DATABASE_URL": DATABASE_URL,
        "REDIS_URL": REDIS_URL,
        "GRAPH_EXTRACTION_ENABLED": "false",
        "INGEST_LEASE_SECONDS": "3",
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
    } | extra
    stub = Path(__file__).with_name("ingest_worker_stub.py")
    return subprocess.Popen([sys.executable, str(stub)], env=env, start_new_session=True)


def _wait(condition, seconds=40):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.2)


def test_worker_killed_halfway_then_recovered_through_real_redis(tmp_path):
    doc = _document(tmp_path)
    hang = tmp_path / "halfway"
    worker.process_document_task.delay(str(doc))

    first = _start_worker(INGEST_STUB_HANG_FILE=str(hang))
    try:
        _wait(hang.exists)
    finally:
        os.killpg(first.pid, signal.SIGKILL)
        first.wait()
    assert _row(doc)["ingest_status"] == "processing"
    assert _chunks(doc) == []  # nothing half-written
    import redis

    assert redis.from_url(REDIS_URL).hlen("unacked") == 1  # late acknowledgement: the job is still in Redis

    time.sleep(3.5)  # the dead worker's lease runs out
    assert worker.sweep_documents_task.run() == {"queued": 1}
    worker.process_document_task.delay(str(doc))  # and a duplicate delivery on top
    second = _start_worker()
    try:
        _wait(lambda: _row(doc)["ingest_status"] == "processed")
        _wait(lambda: redis.from_url(REDIS_URL).llen("uploads") == 0)
    finally:
        os.killpg(second.pid, signal.SIGTERM)
        second.wait(timeout=30)
    chunks = _chunks(doc)
    assert [i for i, _ in chunks] == list(range(len(chunks))) and len(chunks) > 1
    assert _row(doc)["ingest_attempts"] == 2
