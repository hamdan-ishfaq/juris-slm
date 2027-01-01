"""The vLLM provider talks to an OpenAI-compatible server: replies, streaming, errors, timeouts, and the opt-in rule."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
import yaml

from config import Settings
from services import gpu_gate, llm_client
from services.config_security import is_local_url, validate_settings

REPO = Path(__file__).resolve().parents[2]


class _MockVllm:
    """A tiny stand-in for vLLM's /v1/chat/completions. ``mode`` picks the behaviour of the next request."""

    def __init__(self):
        self.mode = "ok"
        self.bodies: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.bodies.append(body)
                if outer.mode == "error":
                    self.send_error(500, "mock failure")
                    return
                if outer.mode == "slow":
                    time.sleep(2.0)
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for token in ["Article ", "6 ", "applies."]:
                        self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': token}}]})}\n\n".encode())
                        self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                    return
                reply = json.dumps({"choices": [{"message": {"content": "Article 6 applies."}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def vllm(monkeypatch):
    server = _MockVllm()
    monkeypatch.setattr(llm_client.settings, "llm_provider", "vllm")
    monkeypatch.setattr(llm_client.settings, "vllm_base_url", server.url)
    monkeypatch.setattr(llm_client.settings, "vllm_model", "test-model")
    monkeypatch.setattr(llm_client.settings, "vllm_timeout_seconds", 0.5)
    monkeypatch.setattr(llm_client.settings, "cloud_llm_opt_in", False)
    yield server
    server.close()


MESSAGES = [{"role": "user", "content": "When is processing lawful?"}]


def test_a_reply_comes_back_and_thinking_is_switched_off(vllm):
    text = asyncio.run(llm_client._vllm_generate(MESSAGES, max_attempts=1))
    assert text == "Article 6 applies."
    body = vllm.bodies[-1]
    assert body["model"] == "test-model"
    assert body["stream"] is False
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


def test_streaming_yields_the_tokens_in_order(vllm):
    async def collect():
        return [chunk async for chunk in llm_client._vllm_generate_stream(MESSAGES)]

    assert "".join(asyncio.run(collect())) == "Article 6 applies."
    assert vllm.bodies[-1]["stream"] is True


def test_a_server_error_is_reported_not_swallowed(vllm):
    vllm.mode = "error"
    with pytest.raises(RuntimeError, match="vLLM request failed"):
        asyncio.run(llm_client._vllm_generate(MESSAGES, max_attempts=1))


def test_a_server_error_while_streaming_is_reported(vllm):
    vllm.mode = "error"

    async def collect():
        return [chunk async for chunk in llm_client._vllm_generate_stream(MESSAGES)]

    with pytest.raises(RuntimeError, match="vLLM stream failed"):
        asyncio.run(collect())


def test_a_slow_server_times_out(vllm):
    vllm.mode = "slow"
    with pytest.raises(RuntimeError, match="vLLM request failed"):
        asyncio.run(llm_client._vllm_generate(MESSAGES, max_attempts=1))


def test_a_slow_stream_times_out(vllm):
    vllm.mode = "slow"

    async def collect():
        return [chunk async for chunk in llm_client._vllm_generate_stream(MESSAGES)]

    with pytest.raises(RuntimeError, match="vLLM stream failed"):
        asyncio.run(collect())


def test_the_answer_path_routes_to_vllm(vllm):
    answer = asyncio.run(llm_client.generate_rag("Article 6 text.", "When is processing lawful?", max_attempts=1))
    assert answer == "Article 6 applies."
    assert vllm.bodies[-1]["model"] == "test-model"


def test_the_model_name_shown_is_the_vllm_model(vllm):
    assert llm_client.active_model_name() == "test-model"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/v1",
        "http://127.0.0.1:8000/v1",
        "http://vllm:8000/v1",
        "http://10.0.0.5:8000/v1",
        "http://192.168.1.20:8000/v1",
        "http://172.16.4.9:8000/v1",
    ],
)
def test_local_and_private_hosts_need_no_opt_in(monkeypatch, url):
    monkeypatch.setattr(llm_client.settings, "cloud_llm_opt_in", False)
    assert is_local_url(url)
    llm_client._require_endpoint_allowed("vllm", url)  # no exception


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.com/v1",
        "http://8.8.8.8:8000/v1",
        "http://vllm.example.org:8000/v1",
        "http://host.docker.internal:8000/v1",
        "ftp://10.0.0.5/v1",
    ],
)
def test_a_public_url_needs_the_cloud_opt_in(monkeypatch, url):
    monkeypatch.setattr(llm_client.settings, "cloud_llm_opt_in", False)
    assert not is_local_url(url)
    with pytest.raises(RuntimeError, match="CLOUD_LLM_OPT_IN"):
        llm_client._require_endpoint_allowed("vllm", url)

    monkeypatch.setattr(llm_client.settings, "cloud_llm_opt_in", True)
    llm_client._require_endpoint_allowed("vllm", url)  # allowed once opted in


def test_a_public_url_makes_no_request_without_opt_in(monkeypatch):
    def no_network(*_args, **_kwargs):
        raise AssertionError("a network client was created")

    monkeypatch.setattr(llm_client.settings, "llm_provider", "vllm")
    monkeypatch.setattr(llm_client.settings, "vllm_base_url", "https://api.example.com/v1")
    monkeypatch.setattr(llm_client.settings, "cloud_llm_opt_in", False)
    monkeypatch.setattr(httpx, "AsyncClient", no_network)

    with pytest.raises(RuntimeError, match="CLOUD_LLM_OPT_IN"):
        asyncio.run(llm_client._vllm_generate(MESSAGES, max_attempts=1))

    async def drain():
        return [chunk async for chunk in llm_client._vllm_generate_stream(MESSAGES)]

    with pytest.raises(RuntimeError, match="CLOUD_LLM_OPT_IN"):
        asyncio.run(drain())
    ok, detail = asyncio.run(llm_client.check_llm_reachable())
    assert ok is False and "CLOUD_LLM_OPT_IN" in detail


def test_startup_refuses_a_public_vllm_url_without_opt_in(monkeypatch):
    monkeypatch.delenv("CLOUD_LLM_OPT_IN", raising=False)
    with pytest.raises(RuntimeError, match="counts as a cloud provider"):
        validate_settings(Settings(LLM_PROVIDER="vllm", VLLM_BASE_URL="https://api.example.com/v1"))
    validate_settings(Settings(LLM_PROVIDER="vllm", VLLM_BASE_URL="http://vllm:8000/v1"))
    validate_settings(Settings(LLM_PROVIDER="vllm", VLLM_BASE_URL="https://api.example.com/v1", CLOUD_LLM_OPT_IN="true"))


def test_ollama_stays_the_default_provider():
    assert Settings().llm_provider == "ollama"
    assert Settings().vllm_base_url == "http://vllm:8000/v1"


def test_vllm_has_its_own_queue_limit(monkeypatch):
    monkeypatch.setattr(gpu_gate.settings, "gpu_queue_limit", 16)
    monkeypatch.setattr(gpu_gate.settings, "vllm_queue_limit", 32)
    monkeypatch.setattr(gpu_gate.settings, "ollama_num_parallel", 1)
    monkeypatch.setattr(gpu_gate.settings, "vllm_max_concurrency", 16)
    monkeypatch.setattr(gpu_gate.settings, "llm_provider", "ollama")
    assert gpu_gate.queue_limit() == 16 and gpu_gate.parallel() == 1
    monkeypatch.setattr(gpu_gate.settings, "llm_provider", "vllm")
    assert gpu_gate.queue_limit() == 32 and gpu_gate.parallel() == 16


def test_the_vllm_compose_profile_is_optional_and_ollama_is_still_the_default():
    text = (REPO / "docker-compose.yml").read_text(encoding="utf-8")
    compose = yaml.safe_load(text)
    assert compose["services"]["vllm"]["profiles"] == ["vllm"]
    assert compose["services"]["api"]["environment"]["LLM_PROVIDER"] == "${LLM_PROVIDER:-ollama}"
    assert compose["services"]["api"]["environment"]["VLLM_BASE_URL"].startswith("${VLLM_BASE_URL:-")
    assert "ports" not in compose["services"]["vllm"]


def test_an_opted_in_public_vllm_host_logs_the_cloud_warning(caplog):
    import logging

    from services.config_security import warn_if_cloud_llm

    cfg = Settings(LLM_PROVIDER="vllm", VLLM_BASE_URL="https://api.example.com/v1", CLOUD_LLM_OPT_IN="true")
    with caplog.at_level(logging.WARNING, logger="jurisguard.config"):
        warn_if_cloud_llm(cfg)
    assert any("CLOUD LLM ENABLED" in r.getMessage() for r in caplog.records)

    caplog.clear()
    local = Settings(LLM_PROVIDER="vllm", VLLM_BASE_URL="http://vllm:8000/v1", CLOUD_LLM_OPT_IN="true")
    with caplog.at_level(logging.WARNING, logger="jurisguard.config"):
        warn_if_cloud_llm(local)
    assert not [r for r in caplog.records if "CLOUD LLM" in r.getMessage()]
