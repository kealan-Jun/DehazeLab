"""Build the maintained opening-plan update; never label it as the missing original."""

import argparse
import re
from pathlib import Path

from build_thesis import append_markdown, configure
from docx import Document

parser = argparse.ArgumentParser()
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
root = Path.cwd()
source = root / "docs/opening_plan_update.md"
doc = Document()
configure(doc)
doc.core_properties.title = "图像去雾课题开题执行方案更新稿"
doc.core_properties.author = ""
doc.add_paragraph("图像去雾课题\n开题执行方案更新稿", style="Title")
doc.add_paragraph(
    "2026年10月15日整理，含执行结果追溯补充。原开题材料身份索引保留，本稿为更新版本。"
)
content = source.read_text().split("\n", 1)[1]
content = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1（\2）", content)
content = re.sub(r"`([^`]+)`", r"\1", content)
append_markdown(doc, content, root)
# Compact comparison tables stay together; long milestone records can span pages.
for table in doc.tables:
    if sum(len(cell.text) for row in table.rows for cell in row.cells) > 500:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    paragraph.paragraph_format.keep_with_next = False
path = args.output
path.parent.mkdir(parents=True, exist_ok=True)
doc.save(path)
print(path)
