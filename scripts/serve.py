#!/usr/bin/env python3
"""Start one local API and persistent worker; built frontend served on same origin."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import uvicorn

from dehaze.api import create_app, load_serving_config


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("configs/serving.yaml"))
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    config = load_serving_config(args.config)
    if args.port is not None:
        config.port = args.port
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    uvicorn.run(create_app(config), host=config.host, port=config.port, workers=1)


if __name__ == "__main__":
    main()
