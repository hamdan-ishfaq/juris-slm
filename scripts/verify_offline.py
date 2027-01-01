#!/usr/bin/env python3
"""Proof that the offline stack has no route to the internet and still answers questions.

Checks, in order:
  1. static: the compose files merge, only the reverse proxy publishes a port, every other service is on the
     internal network, and the built frontend asks no host other than its own for anything.
  2. runtime (needs a Docker daemon): from inside the API and worker containers, connections to public internet
     addresses and to public DNS names must fail; the API must still reach Ollama; the proxy must answer; and,
     when credentials are given, a question must get an answer through the proxy.

Usage (from the repository root):
  cp .env.airgap.example .env
  python3 scripts/verify_offline.py --build-frontend              # static checks + runtime checks
  python3 scripts/verify_offline.py --static-only                 # no Docker needed
  JURIS_PROOF_EMAIL=... JURIS_PROOF_PASSWORD=... python3 scripts/verify_offline.py

The runtime checks start the stack with `docker compose ... up -d --build`. Models must already be in the Ollama
volume, or the question check fails. The egress test was written on a machine without Docker: it has not been run
there. Run it in CI or on the owner's machine before relying on it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_DIST = ROOT / "frontend" / "dist"
PROXY_URL = "http://localhost:8080"
COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.offline.yml"]
INTERNAL_SERVICES = ["db", "cache", "ollama", "migrate", "api", "worker", "worker-reviews", "beat", "mcp"]

# Addresses the offline stack must never reach: a cloud LLM, a font host, a public IP and a plain HTTP site.
EGRESS_TARGETS = [
    "https://openrouter.ai/api/v1/models",
    "https://fonts.googleapis.com/css2?family=IBM+Plex+Sans",
    "https://1.1.1.1/",
    "http://example.com/",
]
EGRESS_DNS_NAMES = ["openrouter.ai", "fonts.gstatic.com", "example.com"]

# Strings that look like URLs in the bundle but are never fetched: XML namespaces and the React error-message link.
ALLOWED_URL_PREFIXES = (
    "http://www.w3.org/",
    "https://reactjs.org/docs/error-decoder.html",
)

failures: list[str] = []


def report(ok: bool, label: str, detail: str = "") -> None:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {label}" + (f" - {detail}" if detail else ""))
    if not ok:
        failures.append(label)


def run(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, timeout=timeout, check=False)


def static_checks() -> None:
    if not (ROOT / ".env").exists():
        report(False, "env file present", "copy .env.airgap.example to .env first (compose reads it)")
        return

    # Profile services (ollama, mcp) are left out of `config` unless their profiles are active, so check them too.
    cfg = run([*COMPOSE, "--profile", "ollama", "--profile", "mcp", "config", "--format", "json"])
    report(cfg.returncode == 0, "compose files merge", cfg.stderr.strip()[:200])
    if cfg.returncode != 0:
        return
    model = json.loads(cfg.stdout)

    internal = model.get("networks", {}).get("internal", {})
    report(internal.get("internal") is True, "internal network has no route out")

    published = {
        name: svc.get("ports", [])
        for name, svc in model["services"].items()
        if svc.get("ports")
    }
    report(
        set(published) == {"proxy"},
        "only the reverse proxy publishes a port",
        f"published by: {sorted(published) or 'nothing'}",
    )

    for name in INTERNAL_SERVICES:
        nets = set((model["services"].get(name, {}).get("networks") or {}).keys())
        report(nets == {"internal"}, f"{name} is on the internal network only", f"networks: {sorted(nets)}")

    api_env = model["services"]["api"].get("environment", {})
    report(api_env.get("LLM_PROVIDER") == "ollama", "API uses the local LLM provider")
    report(api_env.get("OLLAMA_BASE_URL") == "http://ollama:11434", "API reaches Ollama on the internal network")


def frontend_checks(build: bool) -> None:
    if build:
        npm = ["npm", "run", "build"]
        built = run(npm, timeout=300)
        report(built.returncode == 0, "frontend builds", built.stderr.strip()[-200:])
    if not FRONTEND_DIST.exists():
        report(False, "frontend dist present", "run with --build-frontend")
        return

    url_pattern = re.compile(r"(?:https?:)?//[A-Za-z0-9._-]+[^\s\"'<>)]*")
    # Fonts and icons built into the files are base64, where "//" is data and not an address.
    embedded = re.compile(r"data:[\w.+/-]+(?:;[\w=-]+)*;base64,[A-Za-z0-9+/=]+")
    offenders: set[str] = set()
    for path in FRONTEND_DIST.rglob("*"):
        if not path.is_file() or path.suffix not in {".html", ".js", ".css", ".json", ".svg", ".txt", ".map"}:
            continue
        for match in url_pattern.findall(embedded.sub("", path.read_text(encoding="utf-8", errors="ignore"))):
            if not match.startswith(ALLOWED_URL_PREFIXES):
                offenders.add(f"{path.relative_to(FRONTEND_DIST)}: {match[:80]}")
    report(not offenders, "built frontend asks no external host", "; ".join(sorted(offenders)[:5]))


def wait_for_proxy(timeout_s: int = 240) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{PROXY_URL}/health", timeout=5) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(3)
    return False


def exec_in(service: str, python_code: str, timeout: int = 60) -> subprocess.CompletedProcess:
    return run([*COMPOSE, "exec", "-T", service, "python", "-c", python_code], timeout=timeout)


def egress_probe_code(target: str) -> str:
    # Prints BLOCKED only from inside the container, so a container that is not running cannot pass the check.
    return (
        "import sys, urllib.request\n"
        "try:\n"
        f"    urllib.request.urlopen({target!r}, timeout=8)\n"
        "    sys.exit(0)\n"
        "except Exception as exc:\n"
        "    print('BLOCKED', type(exc).__name__, exc)\n"
        "    sys.exit(1)\n"
    )


def dns_probe_code(name: str) -> str:
    return (
        "import socket, sys\n"
        "try:\n"
        f"    socket.gethostbyname({name!r})\n"
        "    sys.exit(0)\n"
        "except OSError as exc:\n"
        "    print('BLOCKED', exc)\n"
        "    sys.exit(1)\n"
    )


def runtime_checks(question_email: str | None, question_password: str | None, skip_question: bool = False) -> None:
    up = run([*COMPOSE, "--profile", "ollama", "up", "-d", "--build"], timeout=1200)
    report(up.returncode == 0, "offline stack starts", up.stderr.strip()[-300:])
    if up.returncode != 0:
        return
    report(wait_for_proxy(), "proxy answers /health on the published port")

    for service in ("api", "worker", "worker-reviews", "beat"):
        for target in EGRESS_TARGETS:
            probe = exec_in(service, egress_probe_code(target))
            report(probe.stdout.startswith("BLOCKED"), f"{service} cannot reach {target}", (probe.stdout or probe.stderr).strip()[-200:])
        for name in EGRESS_DNS_NAMES:
            probe = exec_in(service, dns_probe_code(name))
            report(probe.stdout.startswith("BLOCKED"), f"{service} cannot resolve {name}", (probe.stdout or probe.stderr).strip()[-200:])

    ollama = exec_in(
        "api",
        "import urllib.request, sys\n"
        "sys.exit(0 if urllib.request.urlopen('http://ollama:11434/api/tags', timeout=10).status == 200 else 1)\n",
    )
    report(ollama.returncode == 0, "API reaches Ollama on the internal network", ollama.stderr.strip()[-200:])

    if skip_question:
        print("SKIPPED  a question gets an answer through the proxy (--skip-question: no model in this environment)")
        return
    if not (question_email and question_password):
        report(False, "a question gets an answer through the proxy",
               "not run: set JURIS_PROOF_EMAIL and JURIS_PROOF_PASSWORD")
        return
    ask_question(question_email, question_password)


def _post_json(url: str, body: dict, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode())


def ask_question(email: str, password: str) -> None:
    try:
        token = _post_json(f"{PROXY_URL}/api/v1/auth/login", {"email": email, "password": password})["access_token"]
        answer = _post_json(
            f"{PROXY_URL}/api/v1/chat",
            {"message": "What does GDPR Article 6 say about lawful bases for processing?", "skip_cache": True},
            token,
        )
        text = answer.get("answer", "")
        report(bool(text.strip()), "a question gets an answer through the proxy", f"{len(text)} characters")
    except (urllib.error.URLError, OSError, KeyError, json.JSONDecodeError) as exc:
        report(False, "a question gets an answer through the proxy", str(exc)[:200])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--static-only", action="store_true", help="run only the checks that need no Docker daemon")
    parser.add_argument("--build-frontend", action="store_true", help="run npm run build in frontend/ first")
    parser.add_argument("--skip-question", action="store_true", help="skip the question; for CI, where no model is pulled")
    args = parser.parse_args()

    static_checks()
    frontend_checks(build=args.build_frontend)
    if not args.static_only:
        runtime_checks(os.environ.get("JURIS_PROOF_EMAIL"), os.environ.get("JURIS_PROOF_PASSWORD"), args.skip_question)

    if failures:
        print(f"\n{len(failures)} check(s) failed")
        return 1
    print("\nall checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
