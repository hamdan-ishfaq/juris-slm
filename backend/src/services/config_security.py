"""Production safety checks — fail fast on insecure defaults."""
from __future__ import annotations

import ipaddress
import logging
import os
from urllib.parse import urlparse

from config import Settings, settings as _settings

_WEAK_SECRETS = frozenset(
    {
        "change-me-in-production",
        "your-secret-key-change-in-production",
        "dev-secret-change-in-prod",
        "generate-a-long-random-secret-key-here",
        "secret",
        "changeme",
    }
)


def is_local_url(url: str) -> bool:
    """True for localhost, a service name without dots (a compose service), or an IP address in a private range.

    A host name with dots is not local: we cannot tell where it resolves without asking DNS, so it counts as cloud.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        return False
    host = parsed.hostname or ""
    if not host:
        return False
    if host == "localhost" or "." not in host:
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def validate_settings(cfg: Settings | None = None) -> None:
    """Raise RuntimeError if production-unsafe configuration is detected."""
    s = cfg or _settings
    errors: list[str] = []

    secret = s.auth_secret_key.strip()

    if s.is_production:
        if s.dev_master_enabled:
            errors.append("DEV_MASTER_ENABLED must be false when ENVIRONMENT=production")
        if s.registration_open:
            errors.append("REGISTRATION_OPEN should be false in production")
        if s.expose_openapi:
            errors.append("EXPOSE_OPENAPI should be false in production")
        if len(secret) < 32:
            errors.append("AUTH_SECRET_KEY must be at least 32 characters in production")
        if secret.lower() in _WEAK_SECRETS:
            errors.append("AUTH_SECRET_KEY is a known weak/default value")
        if s.dev_master_enabled and s.dev_master_password in (
            "DevMasterPass123!",
            "password",
            "changeme",
        ):
            errors.append("DEV_MASTER_PASSWORD is too weak for production-like environments")

        # An offline deployment must not hold a cloud key or send traces off the network.
        if s.llm_provider == "ollama" and s.openrouter_api_key.strip():
            errors.append("OPENROUTER_API_KEY must be empty when LLM_PROVIDER=ollama in production")
        endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
        if endpoint and not is_local_url(endpoint):
            errors.append("OTEL_EXPORTER_OTLP_ENDPOINT must point at a collector on the local network in production")

    # Cloud LLM is opt-in in every environment: a copied .env must not send documents off the machine by accident.
    if s.llm_provider.strip().lower() == "openrouter" and not s.cloud_llm_opt_in:
        errors.append(
            "LLM_PROVIDER=openrouter sends question and document text to a cloud provider; "
            "set CLOUD_LLM_OPT_IN=true to allow it, or use LLM_PROVIDER=ollama for offline use"
        )
    if s.llm_provider.strip().lower() == "vllm" and not s.cloud_llm_opt_in and not is_local_url(s.vllm_base_url):
        errors.append(
            "LLM_PROVIDER=vllm with a VLLM_BASE_URL that is not localhost, a compose service or a private address "
            "counts as a cloud provider; set CLOUD_LLM_OPT_IN=true to allow it, or point VLLM_BASE_URL at a local server"
        )

    if errors:
        raise RuntimeError("Insecure configuration:\n  - " + "\n  - ".join(errors))


def warn_if_cloud_llm(cfg: Settings | None = None) -> None:
    """Log one clear warning at startup when the cloud LLM is on."""
    s = cfg or _settings
    provider = s.llm_provider.strip().lower()
    if provider == "openrouter" and s.cloud_llm_opt_in:
        target, model = s.openrouter_base_url, s.openrouter_model
    elif provider == "vllm" and s.cloud_llm_opt_in and not is_local_url(s.vllm_base_url):
        target, model = s.vllm_base_url, s.vllm_model
    else:
        return
    logging.getLogger("jurisguard.config").warning(
        "CLOUD LLM ENABLED: question and document text are sent to %s (model %s). "
        "Set LLM_PROVIDER=ollama and CLOUD_LLM_OPT_IN=false for fully offline use.",
        target,
        model,
    )


def model_location(cfg: Settings | None = None) -> str:
    """Where question and document text goes for the model, from the real settings: "this_machine", "own_network" or "cloud".

    Every address the app sends text to counts: the generation server and Ollama, which also runs the aux model.
    """
    s = cfg or _settings
    provider = s.llm_provider.strip().lower()
    if provider == "openrouter":
        return "cloud"
    urls = [s.ollama_base_url] + ([s.vllm_base_url] if provider == "vllm" else [])
    places = set()
    for url in urls:
        host = urlparse(url.strip()).hostname or ""
        if host in ("localhost", "host.docker.internal") or host.startswith("127.") or (host and "." not in host):
            places.add("this_machine")
        elif is_local_url(url):
            places.add("own_network")
        else:
            places.add("cloud")
    return next(p for p in ("cloud", "own_network", "this_machine") if p in places)


def is_admin_role(role: str) -> bool:
    return role in ("org_admin", "owner")
