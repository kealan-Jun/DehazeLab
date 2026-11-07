import argparse
import json
from pathlib import Path

from dehaze.inference import InferencePipeline, ModelRegistry


def main() -> None:
    parser = argparse.ArgumentParser(description="Strict trained-model or DCP inference")
    parser.add_argument("--model", required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--output")
    parser.add_argument("--registry", default="reports/model_registry.json")
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    source = Path(args.input)
    output = (
        Path(args.output) if args.output else source.with_name(source.stem + f"_{args.model}.png")
    )
    metadata = InferencePipeline(ModelRegistry(args.registry), args.device).infer_image(
        args.model, source, output
    )
    print(json.dumps(metadata, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
