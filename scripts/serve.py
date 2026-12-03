"""
Run the FraudSense API + web UI on http://localhost:8000.

Listens on both loopback addresses (127.0.0.1 and ::1), so "localhost" works whether the
browser resolves it to IPv4 or IPv6. Nothing is exposed to the local network.

    python scripts/serve.py [--port 8000]
"""
from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402


def bind(family: int, host: str, port: int) -> socket.socket | None:
    try:
        s = socket.socket(family, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        s.bind((host, port))
        return s
    except OSError as exc:
        print(f"[serve] could not listen on {host}:{port}: {exc}")
        return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    socks = [s for s in (bind(socket.AF_INET, "127.0.0.1", args.port), bind(socket.AF_INET6, "::1", args.port)) if s]
    if not socks:
        sys.exit(f"Port {args.port} is busy. Stop the other server (pkill -f api_server) or pass --port.")
    from app.api_server import app

    print(f"[serve] FraudSense on http://localhost:{args.port}  (Ctrl+C to stop)")
    server = uvicorn.Server(uvicorn.Config(app, log_level="info"))
    server.run(sockets=socks)


if __name__ == "__main__":
    main()
