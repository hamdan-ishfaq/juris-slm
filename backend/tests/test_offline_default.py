"""Offline is the default: local Ollama, a cloud provider only with an explicit opt-in, and a logged warning when it is on."""
from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest
import yaml

from config import Settings
from services.config_security import model_location, validate_settings, warn_if_cloud_llm

REPO = Path(__file__).resolve().parents[2]
FRONTEND = REPO / "frontend"


def _load_yaml(path: Path) -> dict:
    """Parse a compose file. Its !reset tag means 'replace the base list', so it is dropped: the value is a plain list."""
    text = re.sub(r"!(reset|override)\b", "", path.read_text(encoding="utf-8"))
    return yaml.safe_load(text)


def test_default_llm_provider_is_ollama(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert Settings().llm_provider == "ollama"


def test_cloud_provider_without_opt_in_is_refused(monkeypatch):
    monkeypatch.delenv("CLOUD_LLM_OPT_IN", raising=False)
    cfg = Settings(LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="sk-test")
    with pytest.raises(RuntimeError, match="CLOUD_LLM_OPT_IN"):
        validate_settings(cfg)


def test_cloud_provider_with_opt_in_passes_validation(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    cfg = Settings(LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="sk-test", CLOUD_LLM_OPT_IN="true")
    validate_settings(cfg)


def test_cloud_opt_in_logs_a_clear_warning(caplog):
    cfg = Settings(LLM_PROVIDER="openrouter", OPENROUTER_API_KEY="sk-test", CLOUD_LLM_OPT_IN="true")
    with caplog.at_level(logging.WARNING, logger="jurisguard.config"):
        warn_if_cloud_llm(cfg)
    messages = [r.getMessage() for r in caplog.records if r.name == "jurisguard.config"]
    assert any("CLOUD LLM ENABLED" in m and "openrouter" in m for m in messages)


def test_offline_setup_logs_no_cloud_warning(caplog):
    cfg = Settings(LLM_PROVIDER="ollama")
    with caplog.at_level(logging.WARNING, logger="jurisguard.config"):
        warn_if_cloud_llm(cfg)
    assert not [r for r in caplog.records if "CLOUD LLM" in r.getMessage()]


def test_base_compose_defaults_to_ollama():
    compose = _load_yaml(REPO / "docker-compose.yml")
    assert compose["services"]["api"]["environment"]["LLM_PROVIDER"] == "${LLM_PROVIDER:-ollama}"
    assert compose["services"]["worker"]["environment"]["LLM_PROVIDER"] == "${LLM_PROVIDER:-ollama}"
    assert compose["services"]["api"]["environment"]["CLOUD_LLM_OPT_IN"] == "${CLOUD_LLM_OPT_IN:-false}"


def test_offline_override_puts_services_on_an_internal_network_with_one_published_port():
    override = _load_yaml(REPO / "docker-compose.offline.yml")
    assert override["networks"]["internal"]["internal"] is True

    services = override["services"]
    for name in ("db", "cache", "migrate", "api", "worker", "ollama", "mcp"):
        assert services[name]["networks"] == ["internal"], name
        assert not services[name].get("ports"), name

    assert services["proxy"]["networks"] == ["edge", "internal"]
    assert services["proxy"]["ports"]
    assert services["api"]["environment"]["OLLAMA_BASE_URL"] == "http://ollama:11434"


def test_offline_proxy_only_talks_to_the_api():
    conf = (REPO / "deploy" / "offline" / "nginx.conf").read_text(encoding="utf-8")
    # The address sits in a variable so nginx looks it up again after a restart. There must be no other target.
    assert re.findall(r"^\s*proxy_pass\s+([^;]+);", conf, re.M) == ["$api_upstream"]
    assert re.findall(r"^\s*set\s+\$api_upstream\s+([^;]+);", conf, re.M) == ["http://api:8000"]
    assert "proxy_buffering off" in conf


def test_frontend_loads_no_font_or_asset_from_another_host():
    for rel in ("index.html", "src/styles.css"):
        text = (FRONTEND / rel).read_text(encoding="utf-8")
        assert "googleapis" not in text, rel
        assert "gstatic" not in text, rel
        assert "http://" not in text and "https://" not in text, rel


def test_cloud_call_is_refused_without_opt_in(monkeypatch):
    """The worker skips the API's startup check, so the client itself must refuse before any request is made."""
    import asyncio

    import httpx
    import pytest
    from services import llm_client

    def no_network(*args, **kwargs):
        raise AssertionError("a network client was created")

    monkeypatch.setattr(llm_client.settings, "llm_provider", "openrouter")
    monkeypatch.setattr(llm_client.settings, "openrouter_api_key", "sk-test")
    monkeypatch.setattr(llm_client.settings, "cloud_llm_opt_in", False)
    monkeypatch.setattr(httpx, "AsyncClient", no_network)

    async def drain():
        async for _ in llm_client._openrouter_generate_stream([{"role": "user", "content": "x"}]):
            pass

    with pytest.raises(RuntimeError, match="CLOUD_LLM_OPT_IN"):
        asyncio.run(llm_client._openrouter_generate([{"role": "user", "content": "x"}]))
    with pytest.raises(RuntimeError, match="CLOUD_LLM_OPT_IN"):
        asyncio.run(drain())


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"LLM_PROVIDER": "ollama", "OLLAMA_BASE_URL": "http://host.docker.internal:11434"}, "this_machine"),
        ({"LLM_PROVIDER": "ollama", "OLLAMA_BASE_URL": "http://ollama:11434"}, "this_machine"),
        ({"LLM_PROVIDER": "ollama", "OLLAMA_BASE_URL": "http://192.168.1.20:11434"}, "own_network"),
        ({"LLM_PROVIDER": "ollama", "OLLAMA_BASE_URL": "https://ollama.example.com"}, "cloud"),
        ({"LLM_PROVIDER": "openrouter", "OLLAMA_BASE_URL": "http://localhost:11434"}, "cloud"),
        ({"LLM_PROVIDER": "vllm", "OLLAMA_BASE_URL": "http://localhost:11434",
          "VLLM_BASE_URL": "https://api.example.com/v1"}, "cloud"),
    ],
)
def test_the_ui_is_told_where_text_goes(env, expected):
    assert model_location(Settings(**env)) == expected


def test_published_ports_listen_on_this_machine_only():
    """The database holds every document and Redis has no password, so neither is published to the network."""
    published = {
        name: service["ports"] for name, service in _load_yaml(REPO / "docker-compose.yml")["services"].items()
        if service.get("ports")
    }
    assert {"db", "cache", "api", "mcp", "ollama"} <= set(published)
    open_to_network = [f"{name} {port}" for name, ports in published.items() for port in ports
                       if not str(port).startswith("127.0.0.1:")]
    assert open_to_network == []


def test_production_override_adds_no_published_ports():
    """Compose merges port lists, so an override must say !reset to remove one and must not publish one again."""
    text = (REPO / "docker-compose.prod.yml").read_text(encoding="utf-8")
    prod = _load_yaml(REPO / "docker-compose.prod.yml")["services"]
    assert "ports" not in prod["api"]
    assert text.count("ports: !reset []") == 2
