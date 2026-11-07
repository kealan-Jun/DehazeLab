#!/usr/bin/env python3
"""Download/import official or explicitly vetted archives, retain receipts."""

import argparse
import json
from pathlib import Path

from dehaze.data.download import download_archive, extract_archive, public_google_drive_url
from dehaze.data.storage import CACHE_ROOT, NAS_ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", help="Verified public archive URL; no access-control bypass")
    parser.add_argument("--name", required=True, help="Archive basename")
    parser.add_argument("--sha256", help="Publisher/mirror checksum if actually available")
    parser.add_argument("--max-gib", type=float, default=20)
    parser.add_argument("--extract-to", type=Path)
    parser.add_argument(
        "--archive", type=Path, help="Existing downloaded archive for safe extraction"
    )
    parser.add_argument("--google-drive-id", help="Public ID verified from research-author link")
    parser.add_argument(
        "--split-component",
        action="store_true",
        help="Preserve split ZIP part; validate at assembly",
    )
    parser.add_argument("--expected-bytes", type=int)
    args = parser.parse_args()
    if Path(args.name).name != args.name:
        parser.error("--name must be a basename")
    path = args.archive or NAS_ROOT / "raw" / args.name
    if args.google_drive_id:
        args.url, source = public_google_drive_url(args.google_drive_id)
    else:
        source = args.url
    if args.url:
        receipt = download_archive(
            args.url,
            path,
            args.sha256,
            int(args.max_gib * 1024**3),
            args.split_component,
            args.expected_bytes,
            source,
        )
        print(
            json.dumps(
                {k: receipt[k] for k in ("source_url", "bytes", "sha256", "archive_type")}, indent=2
            )
        )
    elif not args.archive:
        parser.error("--url or --archive required")
    if args.extract_to:
        print(json.dumps(extract_archive(path, CACHE_ROOT / args.extract_to), indent=2))


if __name__ == "__main__":
    main()
