"""Run the local Tawleed HTTP API and web frontend."""
from __future__ import annotations

import os
import uvicorn


if __name__ == "__main__":
    host = os.environ.get("TAWLEED_HOST", "127.0.0.1")
    port = int(os.environ.get("TAWLEED_PORT", "8765"))
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit(
            "Refusing a non-loopback bind by default. Set up authentication and deployment controls before exposing this API."
        )
    uvicorn.run("presentation.api.main:app", host=host, port=port, log_level="info")
