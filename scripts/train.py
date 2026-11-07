"""Run a configured experiment; smoke-only configs never enter the model registry."""

import argparse

from dehaze.config import load_config
from dehaze.training import train_model


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--resume", help="Path to last.pt; exact epoch-boundary restore")
    args = parser.parse_args()
    print(train_model(load_config(args.config), args.resume))


if __name__ == "__main__":
    main()
