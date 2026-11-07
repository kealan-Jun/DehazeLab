import argparse

from dehaze.evaluation.reports import build_reports


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Regenerate reports from traceable actual experiment files"
    )
    parser.add_argument("--run-root", default="/srv/sentinel-data/LocalWorkspaces/DehazeLab/runs")
    parser.add_argument("--output-root", default="reports")
    parser.add_argument("--registry", default="reports/model_registry.json")
    args = parser.parse_args()
    print(build_reports(args.run_root, args.output_root, args.registry))


if __name__ == "__main__":
    main()
