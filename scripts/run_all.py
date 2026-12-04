"""Tüm servisleri lokal olarak başlatır (Docker olmadan). Ctrl+C ile hepsi durur.

    python scripts/run_all.py          # servisleri + crawler'ı başlat (araçlar kapalı gelir)
    python scripts/run_all.py --seed   # + sahip onayını simüle et (seçili araçları aç)
    python scripts/run_all.py --fresh  # registry DB'sini sıfırla
"""

import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


def uvicorn(module: str, port: int) -> list[str]:
    return [sys.executable, "-m", "uvicorn", module, "--host", "127.0.0.1", "--port", str(port),
            "--log-level", "warning"]


# (ad, komut, sağlık kontrolü: ("http", port) | ("tcp", port) | None)
SERVICES = [
    ("idp", uvicorn("mcpgw.idp.app:app", 8001), ("http", 8001)),
    ("registry", uvicorn("mcpgw.registry.app:app", 8002), ("http", 8002)),
    # Akbank senaryosu backend'leri
    ("customer-http", uvicorn("mocks.customer_http.app:app", 8103), ("http", 8103)),
    ("credit-tchan", [sys.executable, "-m", "mocks.credit_tchannel.server", "--port", "8104"], ("tcp", 8104)),
    ("document-mcpfx", [sys.executable, "-m", "mocks.document_native.server", "--port", "8203"], ("tcp", 8203)),
    # Kataloğa girmemiş ekip servisleri: ekipler portaldan kendileri kaydeder
    ("cards-http", uvicorn("mocks.cards_http.app:app", 8105), ("http", 8105)),
    ("fx-native", [sys.executable, "-m", "mocks.fx_native.server", "--port", "8204"], ("tcp", 8204)),
    # Uber referans senaryosu backend'leri
    ("users-http", uvicorn("mocks.users_http.app:app", 8101), ("http", 8101)),
    ("trips-grpc", [sys.executable, "-m", "mocks.trips_grpc.server", "--port", "50051"], ("tcp", 50051)),
    ("logs-mcpfx", [sys.executable, "-m", "mocks.logs_native.server", "--port", "8201"], ("tcp", 8201)),
    ("issues-3p", [sys.executable, "-m", "mocks.jira_3p.server", "--port", "8202"], ("tcp", 8202)),
    # Service mesh + data plane
    ("muttley", [sys.executable, "-m", "mcpgw.muttley"], ("http", 8300)),
    ("gateway", uvicorn("mcpgw.gateway.app:app", 8080), ("http", 8080)),
    ("crawler", [sys.executable, "-m", "mcpgw.crawler.job"], None),
]


def healthy(kind: str, port: int) -> bool:
    try:
        if kind == "http":
            return httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except (httpx.HTTPError, OSError):
        return False


def wait_healthy(name: str, check, timeout: float = 30) -> None:
    if check is None:
        print(f"  ✓ {name:<14} started")
        return
    deadline = time.time() + timeout
    while time.time() < deadline:
        if healthy(*check):
            print(f"  ✓ {name:<14} {check[0]}://127.0.0.1:{check[1]}")
            return
        time.sleep(0.3)
    raise SystemExit(f"{name} did not become healthy on port {check[1]}")


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    if "--fresh" in sys.argv:
        shutil.rmtree(ROOT / "data", ignore_errors=True)
    procs = []
    try:
        for name, cmd, check in SERVICES:
            procs.append(subprocess.Popen(cmd, cwd=ROOT, env=env))
            wait_healthy(name, check)
        if "--seed" in sys.argv:
            subprocess.run([sys.executable, str(ROOT / "scripts" / "seed.py")], cwd=ROOT, env=env, check=True)
        print("\nGateway: http://127.0.0.1:8080/<server>/mcp   (Ctrl+C ile durdur)")
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        print("a service exited unexpectedly")
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait(timeout=10)


if __name__ == "__main__":
    main()
