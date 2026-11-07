"""Write a native Word TOC with page caches verified against an actual PDF render.

Use the original source containing AUTO_TOC and the newest rendered PDF each
iteration. Re-render and repeat until every cached number matches actual pages.
All native equations, SEQ/REF fields and heading bookmarks remain editable.
"""

import argparse
import json
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from pypdf import PdfReader


def normalize(text):
    return re.sub(r"\s+", "", text)


def field(paragraph, instruction, value):
    for kind in ["begin", "instruction", "separate", "value", "end"]:
        r = OxmlElement("w:r")
        if kind in ["begin", "separate", "end"]:
            c = OxmlElement("w:fldChar")
            c.set(qn("w:fldCharType"), kind)
            r.append(c)
        else:
            c = OxmlElement("w:instrText" if kind == "instruction" else "w:t")
            c.text = instruction if kind == "instruction" else str(value)
            c.set(qn("xml:space"), "preserve")
            r.append(c)
        paragraph._p.append(r)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("rendered_pdf", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    doc = Document(args.source)
    pdf_text = [normalize(p.extract_text()) for p in PdfReader(args.rendered_pdf).pages]
    headings = [p for p in doc.paragraphs if re.fullmatch(r"Heading [123]", p.style.name)]
    # The final matching occurrence is the body heading, after any TOC cache.
    pages = []
    for p in headings:
        matches = [i + 1 for i, text in enumerate(pdf_text) if normalize(p.text) in text]
        if not matches:
            raise ValueError(f"Heading not found in rendered PDF: {p.text}")
        pages.append(matches[-1])
    marker = next(p for p in doc.paragraphs if "[[AUTO_TOC]]" in p.text)
    marker.clear()
    field(marker, ' TOC \\o "1-3" \\h \\z \\u ', "")
    # Move the TOC end-field to after the complete cached paragraph sequence.
    end = marker._p[-1]
    marker._p.remove(end)
    cursor = marker._p
    entries = []
    for index, (heading, page) in enumerate(zip(headings, pages, strict=True), 1000):
        bookmark = f"_DehazeTOC{index}"
        start = OxmlElement("w:bookmarkStart")
        start.set(qn("w:id"), str(index))
        start.set(qn("w:name"), bookmark)
        finish = OxmlElement("w:bookmarkEnd")
        finish.set(qn("w:id"), str(index))
        heading._p.insert(0, start)
        heading._p.append(finish)
        p = doc.add_paragraph()
        cursor.addnext(p._p)
        cursor = p._p
        level = int(heading.style.name[-1])
        fmt = p.paragraph_format
        fmt.first_line_indent = Pt(0)
        fmt.left_indent = Cm((level - 1) * 0.5)
        fmt.line_spacing = 1.1
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(3)
        fmt.keep_with_next = False
        fmt.tab_stops.add_tab_stop(Cm(15.5), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        r = p.add_run(heading.text + "\t")
        r.font.size = Pt(11)
        r.bold = level == 1
        field(p, f" PAGEREF {bookmark} \\h ", page)
        for run in p.runs:
            run.font.size = Pt(11)
        entries.append({"heading": heading.text, "page": page, "bookmark": bookmark})
    cursor.append(end)
    doc.save(args.destination)
    args.destination.with_suffix(".toc.json").write_text(
        json.dumps(
            {"source_pdf": str(args.rendered_pdf), "entries": entries}, ensure_ascii=False, indent=2
        )
    )
    print(json.dumps({"entries": len(entries), "destination": str(args.destination)}))


if __name__ == "__main__":
    main()
