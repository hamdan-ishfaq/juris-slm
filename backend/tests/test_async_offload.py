"""Heavy work reached from request code runs on the bounded pool, so the event loop keeps answering (JS-5)."""
from __future__ import annotations

import asyncio
import threading
import time

import httpx
import numpy as np
import pytest

import main
from config import settings
from services import embeddings, gpu_gate, ml_executor, rag, reranker
from services.ml_executor import run_blocking


@pytest.fixture
def fresh_pool(monkeypatch):
    monkeypatch.setattr(settings, "ml_executor_workers", 2)
    ml_executor.reset_for_tests()
    yield
    ml_executor.reset_for_tests()


def test_health_answers_while_an_embedding_runs(monkeypatch):
    """A slow embedder must not hold the event loop: /health has to answer while the embedding is still running."""

    def slow_embed(texts, batch_size=16):
        time.sleep(1.0)
        return np.ones((len(texts), 4), dtype=np.float32)

    monkeypatch.setattr(rag, "embed_texts", slow_embed)
    rag._QUESTION_VECTORS.clear()
    finished = {}

    async def embed():
        await rag._embed_query("When is processing lawful under GDPR Article 6?", use_hyde=False)
        finished["at"] = time.monotonic()

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as client:
            task = asyncio.create_task(embed())
            await asyncio.sleep(0.05)  # the embedding is under way
            started = time.monotonic()
            response = await client.get("/health")
            answered = time.monotonic()
            await task
        return response, started, answered

    response, started, answered = asyncio.run(scenario())
    assert response.status_code == 200
    assert answered - started < 0.1, f"/health took {answered - started:.2f} s while an embedding ran"
    assert answered < finished["at"], "/health waited for the embedding to finish"


def test_blocking_call_runs_off_the_loop(fresh_pool):
    """While a blocking call runs, the loop keeps ticking, and the call runs on a pool thread."""
    thread_names = []

    def blocking():
        thread_names.append(threading.current_thread().name)
        time.sleep(0.2)
        return 7

    async def scenario():
        ticks = []

        async def tick():
            for _ in range(5):
                ticks.append(time.monotonic())
                await asyncio.sleep(0.01)

        value, _ = await asyncio.gather(run_blocking(blocking), tick())
        return value, len(ticks)

    value, ticks = asyncio.run(scenario())
    assert value == 7
    assert ticks == 5
    assert thread_names and thread_names[0].startswith("ml")


def test_pool_size_comes_from_the_setting(monkeypatch):
    monkeypatch.setattr(settings, "ml_executor_workers", 3)
    ml_executor.reset_for_tests()
    assert ml_executor._executor()._max_workers == 3
    ml_executor.reset_for_tests()


def test_embedder_calls_are_serialised(monkeypatch):
    state = {"now": 0, "peak": 0}
    lock = threading.Lock()

    class FakeModel:
        def encode(self, texts, **_kwargs):
            with lock:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return np.ones((len(texts), 4), dtype=np.float32)

    monkeypatch.setattr(embeddings, "get_embedding_model", lambda: FakeModel())
    workers = [threading.Thread(target=embeddings.embed_texts, args=(["a"],)) for _ in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert state["peak"] == 1


def test_reranker_calls_are_serialised(monkeypatch):
    state = {"now": 0, "peak": 0}
    lock = threading.Lock()

    class FakeReranker:
        def predict(self, pairs, **_kwargs):
            with lock:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with lock:
                state["now"] -= 1
            return [0.5 for _ in pairs]

    monkeypatch.setattr(reranker, "get_reranker", lambda: FakeReranker())
    workers = [threading.Thread(target=reranker.score_hits, args=("q", [{"content": "x"}])) for _ in range(4)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    assert state["peak"] == 1


def test_cancelled_queued_call_never_runs(fresh_pool, monkeypatch):
    """With one worker, a call still waiting in the queue is dropped when its request is cancelled."""
    monkeypatch.setattr(settings, "ml_executor_workers", 1)
    ml_executor.reset_for_tests()
    release = threading.Event()
    ran = []

    def blocker():
        release.wait(5)
        ran.append("blocker")

    def queued():
        ran.append("queued")

    async def scenario():
        first = asyncio.create_task(run_blocking(blocker))
        await asyncio.sleep(0.05)
        second = asyncio.create_task(run_blocking(queued))
        await asyncio.sleep(0.05)
        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second
        release.set()
        await first
        return await run_blocking(lambda: "after")

    assert asyncio.run(scenario()) == "after"
    assert ran == ["blocker"]


def test_cancelled_request_releases_its_gpu_slot(monkeypatch):
    released = []
    monkeypatch.setattr(gpu_gate, "acquire", lambda force=False: "ticket-1")
    monkeypatch.setattr(gpu_gate, "release", lambda ticket: released.append(ticket))

    async def scenario():
        async def request():
            async with gpu_gate.interactive_slot():
                await asyncio.sleep(10)

        task = asyncio.create_task(request())
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert released == ["ticket-1"]


@pytest.mark.parametrize("leaves", ["while a part is sent", "between parts", "before the first part"])
def test_slot_is_free_when_the_reader_leaves_a_streamed_answer(monkeypatch, leaves):
    from routers.chat import SlotStreamingResponse

    released = []
    monkeypatch.setattr(gpu_gate, "release", released.append)

    async def parts():
        yield "data: 1\n\n"
        await asyncio.sleep(10)

    async def scenario():
        generator = parts()  # held here, so cleaning it up can't be what frees the slot
        response = SlotStreamingResponse(generator, ticket="ticket-1")
        first_part = asyncio.Event()

        async def send(message):
            if message["type"] == "http.response.start" and leaves == "before the first part":
                raise OSError("reader left")
            if message["type"] == "http.response.body":
                first_part.set()
                if leaves == "while a part is sent":
                    await asyncio.sleep(10)

        async def receive():
            await first_part.wait()
            return {"type": "http.disconnect"}

        try:
            await asyncio.wait_for(response({"type": "http", "asgi": {"spec_version": "2.0"}}, receive, send), 3)
        except Exception as exc:
            assert leaves == "before the first part", exc
        for _ in range(100):
            if released:
                break
            await asyncio.sleep(0.01)
        assert released == ["ticket-1"]
        await generator.aclose()

    asyncio.run(scenario())


def test_unmeasured_figures_do_not_break_the_quality_report(monkeypatch, tmp_path):
    import json

    from routers import admin

    (tmp_path / "ragas_native_latest.json").write_text('{"faithfulness": NaN, "recall": 0.5}', encoding="utf-8")
    monkeypatch.setattr(admin, "REPORTS", tmp_path)
    status = asyncio.run(admin.eval_status(user=None))
    assert json.loads(json.dumps(status["reports"], allow_nan=False)) == {
        "ragas_native": {"faithfulness": None, "recall": 0.5}
    }
