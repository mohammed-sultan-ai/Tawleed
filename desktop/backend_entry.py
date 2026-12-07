"""PyInstaller entry point for the Tawleed local desktop API sidecar."""
from __future__ import annotations

import ipaddress
import multiprocessing
import os

import uvicorn
from presentation.api.main import app


def _runtime_settings() -> tuple[str, int]:
    host = os.environ.get("TAWLEED_HOST", "127.0.0.1").strip()
    try:
        parsed_host = ipaddress.ip_address(host)
    except ValueError as exc:
        raise RuntimeError("TAWLEED_HOST must be a numeric loopback address.") from exc
    if not parsed_host.is_loopback:
        raise RuntimeError("Tawleed Desktop API may only bind to a loopback address.")

    raw_port = os.environ.get("TAWLEED_PORT", "8765")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise RuntimeError("TAWLEED_PORT must be an integer.") from exc
    if not 1 <= port <= 65535:
        raise RuntimeError("TAWLEED_PORT must be between 1 and 65535.")
    return host, port


def main() -> None:
    multiprocessing.freeze_support()
    host, port = _runtime_settings()
    uvicorn.run(
        app,
        host=host,
        port=port,
        workers=1,
        reload=False,
        access_log=False,
        log_level=os.environ.get("TAWLEED_LOG_LEVEL", "info"),
    )


if __name__ == "__main__":
    main()
