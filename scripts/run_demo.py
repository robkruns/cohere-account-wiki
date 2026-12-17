"""Multi-service demo launcher for `make demo`.

Starts:
  - Cohere Account Wiki + Support Console + Bundle Import  -> http://127.0.0.1:8001
  - Embedded Support Agent: Aldervane (Sovereign, default) -> http://127.0.0.1:8101
  - Embedded Support Agent: Northgate (Connected)          -> http://127.0.0.1:8102
  - Embedded Support Agent: Halberd (Air-Gapped)           -> http://127.0.0.1:8103
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and v and k not in os.environ:
            os.environ[k] = v


def main() -> None:
    _load_dotenv()
    host = os.environ.get("ACCOUNT_WIKI_HOST", "127.0.0.1")
    wiki_port = os.environ.get("ACCOUNT_WIKI_PORT", "8001")
    py = sys.executable

    procs: List[subprocess.Popen] = []

    def _shutdown(*_args) -> None:
        print("\n[Demo] Shutting down all services...")
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    services = [
        (
            "Cohere Account Wiki",
            [py, "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(wiki_port)],
            os.environ.copy(),
            f"http://{host}:{wiki_port}",
        ),
        (
            "Embedded Agent — Aldervane (Sovereign)",
            [py, "-m", "uvicorn", "embedded_agent.server:app", "--host", host, "--port", "8101"],
            {
                **os.environ,
                "PROFILE_PATH": str(REPO_ROOT / "deployments" / "aldervane" / "profile.yaml"),
                "COHERE_WIKI_URL": f"http://{host}:{wiki_port}",
            },
            f"http://{host}:8101",
        ),
        (
            "Embedded Agent — Northgate (Connected)",
            [py, "-m", "uvicorn", "embedded_agent.server:app", "--host", host, "--port", "8102"],
            {
                **os.environ,
                "PROFILE_PATH": str(REPO_ROOT / "deployments" / "northgate" / "profile.yaml"),
                "COHERE_WIKI_URL": f"http://{host}:{wiki_port}",
            },
            f"http://{host}:8102",
        ),
        (
            "Embedded Agent — Halberd (Air-Gapped)",
            [py, "-m", "uvicorn", "embedded_agent.server:app", "--host", host, "--port", "8103"],
            {**os.environ, "PROFILE_PATH": str(REPO_ROOT / "deployments" / "halberd" / "profile.yaml")},
            f"http://{host}:8103",
        ),
    ]

    print("=" * 72)
    print("  Cohere Hybrid Support Architecture — Multi-Service Demo")
    print("=" * 72)
    for label, cmd, env, url in services:
        print(f"  Starting {label:<42} -> {url}")
        procs.append(subprocess.Popen(cmd, cwd=str(REPO_ROOT), env=env))
    print("=" * 72)
    print("  Press Ctrl-C to stop all 4 services.")
    print("=" * 72)

    if os.environ.get("NO_BROWSER") != "1":
        time.sleep(2.5)
        try:
            webbrowser.open(f"http://{host}:{wiki_port}")
        except Exception:
            pass

    while True:
        for p in procs:
            if p.poll() is not None:
                _shutdown()
        time.sleep(0.5)


if __name__ == "__main__":
    main()
