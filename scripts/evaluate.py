import argparse

from dehaze.config import load_config
from dehaze.evaluation import evaluate_models, suite_models


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Frozen SOTS final evaluation with per-image evidence"
    )
    parser.add_argument("--suite", default="core", choices=["core", "strengthened"])
    parser.add_argument("--config", default="configs/evaluation.yaml")
    parser.add_argument("--device")
    args = parser.parse_args()
    config = load_config(args.config)
    if args.device:
        config["device"] = args.device
    print(evaluate_models(config, suite_models(args.suite)))


if __name__ == "__main__":
    main()
