"""Render PPTX with bundled LibreOffice in an isolated compatible container."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-pages", type=int, required=True)
    args = parser.parse_args()
    source = args.path.resolve(strict=True)
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    profile = output / "lo-profile"
    profile.mkdir(exist_ok=True)
    env = dict(os.environ, PATH="/usr/bin:/bin")
    subprocess.run(
        [
            str(Path(__file__).with_name("soffice_bundled_container")),
            f"-env:UserInstallation={profile.as_uri()}",
            "--headless",
            "--convert-to",
            "pdf:impress_pdf_Export",
            "--outdir",
            str(output),
            str(source),
        ],
        env=env,
        check=True,
        timeout=120,
    )
    pdf = output / (source.stem + ".pdf")
    if not pdf.is_file():
        raise RuntimeError("LibreOffice did not produce the expected PDF")
    info = subprocess.check_output(["/usr/bin/pdfinfo", str(pdf)], env=env, text=True)
    pages = int(
        next(line.split(":", 1)[1] for line in info.splitlines() if line.startswith("Pages:"))
    )
    if pages != args.expected_pages:
        raise RuntimeError(f"Expected {args.expected_pages} pages, obtained {pages}")
    subprocess.run(
        [
            "/usr/bin/pdftoppm",
            "-png",
            "-scale-to-x",
            "1600",
            "-scale-to-y",
            "900",
            str(pdf),
            str(output / "slide"),
        ],
        env=env,
        check=True,
        timeout=120,
    )
    print(json.dumps({"source": str(source), "pdf": str(pdf), "pages": pages}))


if __name__ == "__main__":
    main()
