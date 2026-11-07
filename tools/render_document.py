"""Use the skill renderer and exact bundled LibreOffice in a compatible container."""

import importlib.util
import os
import tempfile
from pathlib import Path

RENDERER = max(
    Path("/home/x1/.codex/plugins/cache/openai-primary-runtime/documents").glob(
        "*/skills/documents/render_docx.py"
    ),
    key=lambda p: tuple(map(int, p.parents[2].name.split("."))),
)


def main():
    spec = importlib.util.spec_from_file_location("skill_docx_renderer", RENDERER)
    if spec is None or spec.loader is None:
        raise RuntimeError("DOCX renderer unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    os.environ["PATH"] = "/usr/bin:/bin"
    scratch = Path("reports/qa/native_tmp").resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = str(scratch)
    module._resolve_soffice = lambda: str(Path(__file__).with_name("soffice_bundled_container"))
    module.main()


if __name__ == "__main__":
    main()
