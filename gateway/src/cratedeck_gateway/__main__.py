"""Run the gateway: `python -m cratedeck_gateway --config cratedeck.toml`."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import uvicorn

from .app import create_app
from .config import ConfigError, load

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cratedeck-gateway", description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ.get("CRATEDECK_CONFIG", "cratedeck.toml")),
        help="the clusters to serve (default $CRATEDECK_CONFIG, else cratedeck.toml)",
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help=f"address to listen on (default {DEFAULT_HOST}: this machine only)",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    options = parser.parse_args(argv)
    try:
        clusters = load(options.config)
    except ConfigError as error:
        print(f"cratedeck-gateway: {error}", file=sys.stderr)
        return 2
    uvicorn.run(
        create_app(clusters),
        host=options.host,
        port=options.port,
        server_header=False,
        proxy_headers=False,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
