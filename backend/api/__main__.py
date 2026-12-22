"""Serve the API with waitress: ``python -m backend.api`` (host and port from Settings: API_HOST / API_PORT)."""

from __future__ import annotations

import logging

from waitress import serve

from backend.api.main import app
from posrecon.config import get_settings

THREADS = 8


def main() -> None:
    settings = get_settings()
    logging.getLogger("waitress").setLevel(logging.WARNING)
    serve(
        app,
        host=settings.api_host,
        port=settings.api_port,
        threads=THREADS,
        ident="posrecon",
    )


if __name__ == "__main__":
    main()
