#!/usr/bin/env python3
"""Convert complete split ZIP components on verified NAS, then safely cache."""

import argparse
import json
from pathlib import Path

from dehaze.data.download import assemble_split_zip, extract_archive
from dehaze.data.storage import CACHE_ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tail", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--extract-to", type=Path)
    args = parser.parse_args()
    print(json.dumps(assemble_split_zip(args.tail, args.output), indent=2))
    if args.extract_to:
        print(json.dumps(extract_archive(args.output, CACHE_ROOT / args.extract_to), indent=2))


if __name__ == "__main__":
    main()
