"""Deterministic academic DOCX from maintained prose; no invented experiment values.

Execute using the Codex bundled document Python runtime. Rendering and visual
review remain separate shipping gates documented in the project status.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

BODY_FONT = "Noto Serif CJK SC"
HEADING_FONT = "Noto Sans CJK SC"
CITATION_PATTERN = re.compile(r"\[([A-Za-z]+\d{4}(?:,[A-Za-z]+\d{4})*)\]")


def identity_cover_lines(root: Path) -> list[str]:
    """Visible cover fields from the user-confirmed source profile."""
    path = root / "docs/student_identity.json"
    if not path.is_file():
        return [
            "姓名：待填写",
            "学号：待填写",
            "指导教师：待填写",
            "学校与学院：待填写",
            "专业：待填写",
        ]
    person = json.loads(path.read_text())
    advisors = "、".join(
        a["name"] + "（" + a.get("title", a.get("organization", "")) + "）"
        for a in person["advisors"]
    )
    return [
        f"姓名：{person['name']}    学号：{person['student_id']}",
        f"指导教师：{advisors}",
        f"学校：{person['school']}",
        f"学院：{person['college']}    专业：{person['major']}",
        f"班级：{person['class']}",
    ]


def reference_map(root: Path) -> dict[str, int]:
    references = json.loads((root / "docs/references/references_display.json").read_text())
    mapping = {}
    for index, reference in enumerate(references, 1):
        key = re.match(r"\[([A-Za-z]+\d{4})\]", reference)
        if not key or key[1] in mapping:
            raise ValueError("Reference keys must be unique and present")
        mapping[key[1]] = index
    return mapping


def add_cited_text(paragraph, text: str, mapping: dict[str, int]) -> None:
    """Retain source keys in Markdown, render consistent numbered citations."""
    position = 0
    for citation in CITATION_PATTERN.finditer(text):
        paragraph.add_run(text[position : citation.start()])
        keys = citation[1].split(",")
        if any(key not in mapping for key in keys):
            raise ValueError(f"Unregistered reference: {citation[1]}")
        run = paragraph.add_run("[" + ",".join(str(mapping[key]) for key in keys) + "]")
        run.font.superscript = True
        run.font.size = Pt(10)
        position = citation.end()
    paragraph.add_run(text[position:])


def math_run(text: str):
    run = OxmlElement("m:r")
    content = OxmlElement("m:t")
    content.text = text
    run.append(content)
    return run


def native_equation(doc, name: str) -> None:
    """Small native OMML equations; rendering is the compatibility check."""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    math = OxmlElement("m:oMath")
    if name == "scattering":
        math.append(math_run("I(x)=J(x)t(x)+A[1−t(x)]"))
    elif name == "restoration":
        accent = OxmlElement("m:acc")
        prop = OxmlElement("m:accPr")
        char = OxmlElement("m:chr")
        char.set(qn("m:val"), "̂")
        prop.append(char)
        accent.append(prop)
        base = OxmlElement("m:e")
        base.append(math_run("J"))
        accent.append(base)
        math.append(accent)
        math.append(math_run("=K⊙I−K+1"))
    elif name == "psnr":
        math.append(math_run("PSNR=−10 "))
        sub = OxmlElement("m:sSub")
        base = OxmlElement("m:e")
        base.append(math_run("log"))
        lower = OxmlElement("m:sub")
        lower.append(math_run("10"))
        sub.extend([base, lower])
        math.append(sub)
        math.append(math_run("(MSE)"))
    elif name == "softplus":
        math.append(math_run("K=ln(1+"))
        superscript = OxmlElement("m:sSup")
        base = OxmlElement("m:e")
        base.append(math_run("e"))
        upper = OxmlElement("m:sup")
        upper.append(math_run("z"))
        superscript.extend([base, upper])
        math.append(superscript)
        math.append(math_run(")"))
    else:
        raise ValueError(f"Unknown native equation: {name}")
    p._p.append(math)
    p.add_run("    （")
    field(p, " SEQ Equation ", str(len(doc._element.xpath(".//m:oMath"))))
    p.add_run("）")


def field(paragraph, instruction: str, display: str = "") -> None:
    start = OxmlElement("w:fldChar")
    start.set(qn("w:fldCharType"), "begin")
    code = OxmlElement("w:instrText")
    code.set(qn("xml:space"), "preserve")
    code.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = display
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    for element in (start, code, separate, text, end):
        paragraph.add_run()._r.append(element)


def count_body(text: str) -> int:
    """Count CJK ideographs plus English words; exclude headings/tables/code/figures."""
    lines = []
    code = False
    for line in text.splitlines():
        if line.startswith("```"):
            code = not code
            continue
        if code or line.lstrip().startswith(("#", "|", "![", ">", "@@equation:", "@@table:")):
            continue
        # Citation IDs, URLs and inline source paths are metadata rather than prose.
        line = re.sub(r"\[[A-Za-z]+\d{4}(?:,[A-Za-z]+\d{4})*\]", "", line)
        line = re.sub(r"https?://\S+|`[^`]+`", "", line)
        lines.append(line)
    visible = "\n".join(lines)
    return len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", visible)) + len(
        re.findall(r"\b[A-Za-z]+(?:'[A-Za-z]+)?\b", visible)
    )


def configure(doc) -> None:
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2.5)
    section.left_margin = Cm(3)
    section.right_margin = Cm(2.5)
    for name in ["Normal", "Title", "Subtitle", "Heading 1", "Heading 2", "Heading 3", "Caption"]:
        style = doc.styles[name]
        style.font.name = (
            HEADING_FONT if name in {"Title", "Heading 1", "Heading 2", "Heading 3"} else BODY_FONT
        )
        style._element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), style.font.name)
        style.font.color.rgb = RGBColor(0, 0, 0)
        for border in style._element.xpath(".//w:pBdr"):
            border.getparent().remove(border)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.first_line_indent = Pt(24)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.widow_control = True
    doc.styles["Title"].font.size = Pt(22)
    doc.styles["Title"].paragraph_format.first_line_indent = Pt(0)
    doc.styles["Subtitle"].font.italic = False
    doc.styles["Subtitle"].paragraph_format.first_line_indent = Pt(0)
    doc.styles["Caption"].font.size = Pt(10)
    doc.styles["Caption"].font.bold = False
    doc.styles["Caption"].paragraph_format.first_line_indent = Pt(0)
    for level, size in [(1, 16), (2, 14), (3, 12)]:
        style = doc.styles[f"Heading {level}"]
        style.font.size = Pt(size)
        style.font.bold = True
        style.paragraph_format.first_line_indent = Pt(0)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(12)
        style.paragraph_format.space_after = Pt(6)
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.first_line_indent = Pt(0)
    field(p, " PAGE ", "1")
    settings = doc.settings._element
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    settings.append(update)


def append_markdown(doc, text: str, root: Path) -> None:
    paragraph_lines = []
    table_lines = []
    table_title = "统计与比较"
    in_code = False
    mapping = reference_map(root)

    def flush():
        if paragraph_lines:
            p = doc.add_paragraph()
            add_cited_text(p, " ".join(paragraph_lines), mapping)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            paragraph_lines.clear()

    def flush_table():
        if not table_lines:
            return
        rows = [
            [cell.strip() for cell in line.strip().strip("|").split("|")] for line in table_lines
        ]
        rows = [row for row in rows if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in row)]
        if any(len(row) != len(rows[0]) for row in rows):
            raise ValueError("Evidence table has inconsistent column count")
        caption = doc.add_paragraph(style="Caption")
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        caption.paragraph_format.keep_with_next = True
        caption.add_run("表 ")
        field(caption, " SEQ Table ", str(len(doc.tables) + 1))
        caption.add_run("  " + table_title)
        table = doc.add_table(rows=len(rows), cols=len(rows[0]))
        table.style = "Table Grid"
        for row_index, values in enumerate(rows):
            row_properties = table.rows[row_index]._tr.get_or_add_trPr()
            row_properties.append(OxmlElement("w:cantSplit"))
            if row_index == 0:
                row_properties.append(OxmlElement("w:tblHeader"))
            for column_index, value in enumerate(values):
                cell = table.cell(row_index, column_index)
                paragraph = cell.paragraphs[0]
                paragraph.paragraph_format.first_line_indent = Pt(0)
                # Keep compact research tables together with their captions.
                paragraph.paragraph_format.keep_with_next = row_index < len(rows) - 1
                paragraph.paragraph_format.line_spacing = 1.2
                paragraph.paragraph_format.space_after = Pt(4)
                paragraph.paragraph_format.space_before = Pt(4)
                add_cited_text(paragraph, value, mapping)
                for run in paragraph.runs:
                    run.font.size = Pt(10)
                    run.font.bold = row_index == 0
        table_lines.clear()
        spacer = doc.add_paragraph()
        spacer.paragraph_format.first_line_indent = Pt(0)
        spacer.paragraph_format.line_spacing = 1
        spacer.paragraph_format.space_after = Pt(0)
        spacer.add_run().font.size = Pt(6)

    for line in text.splitlines():
        if line.startswith("|") and not in_code:
            flush()
            table_lines.append(line)
            continue
        flush_table()
        if line.startswith("```"):
            flush()
            in_code = not in_code
            continue
        if in_code:
            continue  # Large source listings do not belong in the thesis body.
        if not line.strip():
            flush()
            continue
        match = re.match(r"^(#{1,3})\s+(.+)$", line)
        if match:
            flush()
            heading = doc.add_heading(match[2], level=len(match[1]))
            if len(match[1]) == 1 and len(doc.paragraphs) > 12:
                heading.paragraph_format.page_break_before = True
        elif line.startswith("@@equation:"):
            flush()
            native_equation(doc, line.split(":", 1)[1].strip())
        elif line.startswith("@@table:"):
            flush()
            table_title = line.split(":", 1)[1].strip()
        elif line.startswith("!["):
            flush()
            figure = re.match(r"!\[(.*?)\]\((.*?)\)", line)
            if not figure:
                raise ValueError(f"Malformed figure: {line}")
            image_path = (root / figure[2]).resolve()
            if not image_path.is_file():
                raise FileNotFoundError(image_path)
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.first_line_indent = Pt(0)
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.line_spacing = 1
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(6)
            p.add_run().add_picture(str(image_path), width=Cm(15))
            caption = doc.add_paragraph(style="Caption")
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption.add_run("图 ")
            start = OxmlElement("w:bookmarkStart")
            start.set(qn("w:id"), str(len(doc.inline_shapes)))
            start.set(qn("w:name"), f"_Figure{len(doc.inline_shapes)}")
            end = OxmlElement("w:bookmarkEnd")
            end.set(qn("w:id"), str(len(doc.inline_shapes)))
            caption._p.append(start)
            field(caption, " SEQ Figure ", str(len(doc.inline_shapes)))
            caption._p.append(end)
            caption.add_run("  " + figure[1])
            reference = doc.add_paragraph()
            reference.paragraph_format.first_line_indent = Pt(0)
            reference.add_run("图 ")
            field(
                reference, f" REF _Figure{len(doc.inline_shapes)} \\h ", str(len(doc.inline_shapes))
            )
            reference.add_run(" 的源文件与生成方法见图表证据索引。")
        else:
            paragraph_lines.append(line.removeprefix("- "))
    flush()
    flush_table()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--final", action="store_true")
    parser.add_argument("--output", default="deliverables/thesis_stage.docx")
    args = parser.parse_args()
    root = Path.cwd()
    chapters = sorted((root / "docs/thesis").glob("[0-9][0-9]_*.md"))
    if not chapters:
        raise SystemExit("No substantive thesis chapters exist")
    counts = {p.name: count_body(p.read_text(encoding="utf-8")) for p in chapters}
    total = sum(counts.values())
    if args.final:
        gate_path = root / "reports/completion_gate.json"
        gate = json.loads(gate_path.read_text()) if gate_path.is_file() else {}
        # Final manuscript authoring precedes final page review and overall handoff.
        # Check concrete experiment/software prerequisites, not the overall flag
        # whose completion itself depends on this document being built/reviewed.
        prerequisites = (
            "core_formal_runs_complete",
            "final_test_complete",
            "experiment_results_verified",
            "neural_web_accepted",
        )
        if total < 20_000 or not all(gate.get(key) for key in prerequisites):
            raise SystemExit(
                "Final thesis blocked: substantive count, real experiments and system acceptance required"
            )
    doc = Document()
    configure(doc)
    doc.core_properties.title = "基于多尺度注意力网络的图像去雾系统设计与实现"
    doc.core_properties.author = ""
    doc.add_paragraph("基于多尺度注意力网络的\n图像去雾系统设计与实现", style="Title")
    doc.add_paragraph("本科毕业设计" if args.final else "本科毕业设计阶段稿", style="Subtitle")
    for text in identity_cover_lines(root):
        p = doc.add_paragraph(text)
        p.paragraph_format.first_line_indent = Pt(0)
    if not args.final:
        doc.add_paragraph(
            "正式实验尚未全部完成，阶段稿中的方法、设计与已执行验证可审阅，最终质量结论与实验图表须由真实训练和冻结测试补齐。"
        )
    doc.add_page_break()
    toc_title = doc.add_paragraph("目录")
    toc_title.paragraph_format.first_line_indent = Pt(0)
    toc_title.runs[0].font.size = Pt(16)
    toc_title.runs[0].font.bold = True
    doc.add_paragraph("[[AUTO_TOC]]")
    doc.add_page_break()
    front = root / "docs/thesis/front_matter.md"
    if front.is_file():
        append_markdown(doc, front.read_text(encoding="utf-8"), root)
    for chapter in chapters:
        append_markdown(doc, chapter.read_text(encoding="utf-8"), root)
    doc.add_page_break()
    doc.add_heading("参考文献", level=1)
    refs = root / "docs/references/references_display.json"
    if refs.exists():
        for index, ref in enumerate(json.loads(refs.read_text()), 1):
            p = doc.add_paragraph(re.sub(r"^\[[A-Za-z]+\d{4}\]", f"[{index}]", ref))
            p.paragraph_format.first_line_indent = Pt(0)
    mapping = reference_map(root)
    used_keys = {
        key
        for chapter in chapters
        for citation in CITATION_PATTERN.finditer(chapter.read_text(encoding="utf-8"))
        for key in citation[1].split(",")
    }
    if used_keys != set(mapping):
        raise ValueError(f"Citation/reference mismatch: {used_keys ^ set(mapping)}")
    (root / "reports/reference_crosscheck.json").write_text(
        json.dumps(
            {
                "key_to_number": mapping,
                "used_keys": sorted(used_keys),
                "all_references_cited": True,
                "all_citations_registered": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    destination = root / args.output
    destination.parent.mkdir(parents=True, exist_ok=True)
    doc.save(destination)
    (root / "reports/thesis_word_count.json").write_text(
        json.dumps(
            {
                "scope": "visible substantive body only; excludes headings, tables, numbers, citations, code, cover, abstract, references, appendix",
                "chapters": counts,
                "total": total,
                "minimum": 20_000,
                "meets_minimum": total >= 20_000,
                "inputs_sha256": {
                    str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in chapters
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    lines = [
        "# 论文正文有效字数核算",
        "",
        "仅统计实质正文中文汉字与英文单词，排除标题、标点、纯数字、引用标记、表格、代码及前后置材料。此计数保守，不等同学校尚未提供的专用统计口径。",
        "",
        "| 章文件 | 有效字数 |",
        "|---|---:|",
    ]
    lines += [f"| {name} | {count} |" for name, count in counts.items()]
    lines += [
        f"| 总计 | {total} |",
        "",
        f"20,000字门槛：{'达到' if total >= 20_000 else '尚未达到'}。字数达标不替代实验完成与排版验收。",
        "",
        "复算：`python scripts/build_documents.py`；导出只生成DOCX，渲染、目录刷新和逐页视觉检查另行执行。",
    ]
    (root / "reports/thesis_word_count.md").write_text("\n".join(lines), encoding="utf-8")
    print(
        json.dumps(
            {
                "output": str(destination),
                "substantive_words": total,
                "kind": "final" if args.final else "stage",
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
