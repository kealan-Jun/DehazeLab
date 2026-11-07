"""Fill the retained school DOCX by changing only declared OOXML package parts.

Use the Codex bundled Python runtime. Original source/template/result evidence
and earlier deliverables are never rewritten. No office save/round trip is used.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree as E
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/thesis_school_draft_20261021"
TEMPLATE = ROOT / "reports/source_materials/school_thesis_format_20261021.docx"
QA = ROOT / "reports/qa/school_draft_20261021"
TEMPLATE_SHA = "a520a181a14ff629ef797887d65ab80f09c70a80ea9ee120f78ec5a8232fe182"
NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
    "v": "urn:schemas-microsoft-com:vml",
    "o": "urn:schemas-microsoft-com:office:office",
}
CITE = re.compile(r"\[([A-Za-z]+\d{4}(?:,[A-Za-z]+\d{4})*)\]")
WIDTH = 11906 - 1474 * 2


def q(name):
    prefix, local = name.split(":", 1)
    return f"{{{NS[prefix]}}}{local}"


def element(tag, **attrs):
    node = E.Element(q(tag))
    for k, v in attrs.items():
        node.set(q("w:" + k), str(v))
    return node


def set_child(parent, name, **attrs):
    for old in parent.findall(q(name)):
        parent.remove(old)
    node = element(name, **attrs)
    parent.append(node)
    return node


def xml(node):
    return E.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)


def rpr(font="宋体", size=24, bold=False, latin="Times New Roman"):
    node = element("w:rPr")
    set_child(node, "w:rFonts", ascii=latin, hAnsi=latin, eastAsia=font, cs=latin)
    set_child(node, "w:color", val="000000")
    set_child(node, "w:sz", val=size)
    set_child(node, "w:szCs", val=size)
    set_child(node, "w:b", val="1" if bold else "0")
    set_child(node, "w:bCs", val="1" if bold else "0")
    return node


def run(text="", props=None):
    node = element("w:r")
    node.append(copy.deepcopy(props) if props is not None else rpr())
    chunks = re.split(r"([\t\n])", text)
    for chunk in chunks:
        if chunk in ["\t", "\n"]:
            node.append(element("w:tab" if chunk == "\t" else "w:br"))
        elif chunk:
            t = element("w:t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = chunk
            node.append(t)
    return node


def props_of(p):
    pr = p.find(q("w:pPr"))
    if pr is None:
        pr = element("w:pPr")
        p.insert(0, pr)
    return pr


def paragraph(
    template,
    text=None,
    font="宋体",
    size=24,
    bold=False,
    align=None,
    first=None,
    before=0,
    after=0,
    line=400,
    keep=False,
    outline=None,
    page=False,
):
    p = copy.deepcopy(template)
    for k in list(p.attrib):
        del p.attrib[k]
    for child in list(p):
        if child.tag != q("w:pPr"):
            p.remove(child)
    pr = props_of(p)
    for name in ["w:sectPr", "w:numPr", "w:shd", "w:tabs", "w:framePr", "w:rPr"]:
        for old in pr.findall(q(name)):
            pr.remove(old)
    set_child(pr, "w:spacing", line=line, lineRule="exact", before=before, after=after)
    set_child(pr, "w:keepNext", val=int(keep))
    set_child(pr, "w:keepLines", val=0)
    set_child(pr, "w:widowControl", val=1)
    set_child(pr, "w:snapToGrid", val=0)
    set_child(pr, "w:pageBreakBefore", val=int(page))
    if align is not None:
        set_child(pr, "w:jc", val=align)
    if first is not None:
        set_child(pr, "w:ind", left=0, right=0, firstLine=first)
    if outline is not None:
        set_child(pr, "w:outlineLvl", val=outline)
    else:
        for old in pr.findall(q("w:outlineLvl")):
            pr.remove(old)
    pr.append(rpr(font, size, bold))
    if text is not None:
        p.append(run(text, rpr(font, size, bold)))
    return p


def field(p, instruction, value, size=24):
    for kind in ["begin", "code", "separate", "value", "end"]:
        r = run(props=rpr(size=size))
        if kind in ["begin", "separate", "end"]:
            r.append(element("w:fldChar", fldCharType=kind))
        else:
            t = element("w:instrText" if kind == "code" else "w:t")
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            t.text = instruction if kind == "code" else str(value)
            r.append(t)
        p.append(r)


def body_count(text):
    lines = [s for s in text.splitlines() if not s.startswith(("#", "|", "![", "@@", "```"))]
    value = CITE.sub("", "\n".join(lines))
    value = re.sub(r"https?://\S+|`[^`]+`", "", value)
    return len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]", value)) + len(
        re.findall(r"\b[A-Za-z]+(?:'[A-Za-z]+)?\b", value)
    )


def main():
    global SOURCE, QA
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--page-cache", type=Path)
    ap.add_argument("--source", type=Path, default=SOURCE)
    ap.add_argument("--qa", type=Path, default=QA)
    ap.add_argument("--font-bundle", type=Path)
    args = ap.parse_args()
    SOURCE = args.source.resolve()
    QA = args.qa.resolve()
    if hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() != TEMPLATE_SHA:
        raise ValueError("Retained template differs from inspected reference")
    if not (QA / "artifact.md").is_file():
        raise ValueError("Distilled template contract missing")
    with ZipFile(TEMPLATE) as z:
        package = {n: z.read(n) for n in z.namelist()}
    doc = E.fromstring(package["word/document.xml"])
    body = doc.find(q("w:body"))
    source_ps = body.findall(q("w:p"))
    sections = doc.xpath("//w:sectPr", namespaces=NS)
    patterns = [copy.deepcopy(p) for p in source_ps]
    # Remove only the sample's instructional callouts and orphaned sample anchors.
    for p in patterns:
        for node in list(p.xpath(".//*[local-name()='AlternateContent']")):
            node.getparent().remove(node)
        for node in list(
            p.xpath(
                ".//w:bookmarkStart|.//w:bookmarkEnd|.//w:commentRangeStart|.//w:commentRangeEnd|.//w:commentReference",
                namespaces=NS,
            )
        ):
            node.getparent().remove(node)
    for child in list(body):
        body.remove(child)
    person = json.loads((ROOT / "docs/student_identity.json").read_text())
    title = "基于多尺度注意力网络的图像去雾系统设计与实现"
    refs = json.loads((SOURCE / "references.json").read_text())
    chapters = [(p, p.read_text()) for p in sorted(SOURCE.glob("[0-9][0-9]_*.md"))]
    mapping = {}
    for _, text in chapters:
        for m in CITE.finditer(text):
            for key in m[1].split(","):
                if key not in refs:
                    raise ValueError("Unregistered reference " + key)
                mapping.setdefault(key, len(mapping) + 1)
    if set(mapping) != set(refs) or len(mapping) < 15:
        raise ValueError("Every reference must be cited; at least 15 required")
    page_cache = json.loads(args.page_cache.read_text()) if args.page_cache else {}
    headings, figures, tables, equations = [], [], [], []
    counters = defaultdict(int)
    book_id = 1000
    additions = {}
    relationships = E.fromstring(package["word/_rels/document.xml.rels"])
    types = E.fromstring(package["[Content_Types].xml"])

    def append(p):
        body.append(p)
        return p

    def blank(height=400):
        return append(paragraph(patterns[0], "", first=0, line=height))

    def new_page():
        p = paragraph(patterns[0], "", first=0, line=20)
        p.append(run())
        p[-1].append(element("w:br", type="page"))
        return append(p)

    def section_break(index):
        p = paragraph(patterns[0], "", first=0, line=20)
        pr = props_of(p)
        s = copy.deepcopy(sections[index])
        if index == 2:
            # Continue the Roman pagination established at the Chinese abstract.
            num = s.find(q("w:pgNumType"))
            if num is not None:
                s.remove(num)
            set_child(s, "w:pgNumType", fmt="upperRoman")
        pr.append(s)
        append(p)

    def cited(p, text, size=24):
        pos = 0
        for m in CITE.finditer(text):
            p.append(run(text[pos : m.start()], rpr(size=size)))
            numbers = [mapping[key] for key in m[1].split(",")]
            rr = rpr(size=size)
            rr.append(element("w:vertAlign", val="superscript"))
            p.append(run("[" + ",".join(map(str, numbers)) + "]", rr))
            pos = m.end()
        p.append(run(text[pos:], rpr(size=size)))
        return p

    def text_p(text):
        return append(cited(paragraph(patterns[139], first=480, align="both"), text))

    def bookmark(p, name):
        nonlocal book_id
        book_id += 1
        start = element("w:bookmarkStart", id=book_id, name=name)
        end = element("w:bookmarkEnd", id=book_id)
        p.insert(1, start)
        p.append(end)

    def heading(text, level, special=None):
        idx = (137, 138, 141)[level - 1]
        if level > 1:
            text = re.sub(r"^(\d+(?:\.\d+)+)\s+", r"\1  ", text)
        p = paragraph(
            patterns[idx],
            text,
            font="黑体" if level < 3 else "宋体",
            size=(30, 28, 24)[level - 1],
            bold=True,
            align="center" if level == 1 else "left",
            first=0,
            before=400 if level == 1 else 0,
            keep=True,
            outline=level - 1,
            page=level == 1,
        )
        if text == "致 谢":
            set_child(props_of(p), "w:spacing", before=400, after=400, line=400, lineRule="exact")
        if special == "references":
            for prop in p.xpath("./w:r/w:rPr/w:sz|./w:r/w:rPr/w:szCs", namespaces=NS):
                prop.set(q("w:val"), "32")
            set_child(props_of(p), "w:spacing", before=400, after=400, line=400, lineRule="exact")
        elif special == "appendix":
            for prop in p.xpath("./w:r/w:rPr/w:sz|./w:r/w:rPr/w:szCs", namespaces=NS):
                prop.set(q("w:val"), "32")
            set_child(props_of(p), "w:spacing", before=400, after=400, line=400, lineRule="exact")
        append(p)
        name = f"_SchoolHeading{len(headings) + 1:03d}"
        bookmark(p, name)
        headings.append({"text": text, "level": level, "bookmark": name})
        return p

    def caption(text, number, kind):
        p = paragraph(
            patterns[157 if kind == "图" else 162],
            f"{kind}{number}  {text}",
            size=24,
            bold=True,
            align="center",
            first=0,
            before=80,
            after=80,
            keep=kind == "表",
        )
        append(p)
        return p

    # First cover: original logo and native decorative faces; explicit spacing
    # replaces the unstable accumulation of sample blank paragraphs.
    blank(1000)
    append(copy.deepcopy(patterns[4]))
    blank(240)
    for idx in [5, 7, 9]:
        p = copy.deepcopy(patterns[idx])
        set_child(
            props_of(p),
            "w:spacing",
            before=0,
            after=200,
            line=1000 if idx == 7 else 600,
            lineRule="exact",
        )
        append(p)
    blank(800)
    for idx, value in [
        (14, person["name"]),
        (15, person["student_id"]),
        (16, "人工智能学院"),
        (17, person["major"]),
        (18, "姚成　　高龙"),
    ]:
        original = "".join(patterns[idx].xpath("./w:r/w:t/text()", namespaces=NS))
        label = original.split("：")[0] + "："
        p = paragraph(patterns[idx], label + value, size=27, line=440)
        append(p)
    blank(1300)
    append(paragraph(patterns[28], "二〇二七年　月", size=32, bold=True, align="center", first=0))
    new_page()
    # Title/identity cover, keeping English title around the upper quarter.
    blank(1500)
    append(paragraph(patterns[38], title, font="黑体", size=36, bold=True, align="center", first=0))
    blank(400)
    for line in [
        "Design and Implementation of an",
        "Image Dehazing System Based on a",
        "Multi-Scale Attention Network",
    ]:
        append(paragraph(patterns[40], line, size=36, bold=True, align="center", first=0, line=440))
    blank(1600)
    for idx, value in [
        (47, person["name"]),
        (48, "人工智能学院"),
        (49, person["major"]),
        (50, person["class"]),
        (51, "姚成　　高龙"),
    ]:
        label = (
            "".join(patterns[idx].xpath("./w:r/w:t/text()", namespaces=NS)).split("：")[0] + "："
        )
        append(paragraph(patterns[idx], label + value, size=27, bold=True, line=600))
    blank(1100)
    append(
        paragraph(
            patterns[57],
            person["school"],
            font="华文行楷",
            size=36,
            bold=True,
            align="center",
            first=0,
            line=600,
        )
    )
    append(
        paragraph(
            patterns[58],
            "JILIN INTERNATIONAL STUDIES UNIVERSITY",
            size=24,
            bold=True,
            align="center",
            first=0,
        )
    )
    new_page()
    blank(400)
    for idx in [59, 60, 61, 62, 63, 64]:
        append(copy.deepcopy(patterns[idx]))
    new_page()
    blank(400)
    for idx in [88, 89, 90, 91, 92]:
        append(copy.deepcopy(patterns[idx]))
    section_break(0)

    # Abstracts share one Roman-numbered section, with an explicit page break.
    front = (SOURCE / "front_matter.md").read_text()
    cn, en = front.split("# Abstract", 1)
    for is_en, text in [(False, cn), (True, en)]:
        if is_en:
            new_page()
        blank(400)
        append(
            paragraph(
                patterns[116 if is_en else 96],
                "Abstract" if is_en else "摘 要",
                font="宋体" if is_en else "黑体",
                size=36 if is_en else 32,
                bold=True,
                align="center",
                first=0,
            )
        )
        blank(400)
        for block in re.split(r"\n\s*\n", text.strip()):
            if not block.strip() or block.startswith("#"):
                continue
            key = "Key words:" if is_en else "关键词："
            if block.startswith(key):
                blank(400)
                p = paragraph(
                    patterns[121 if is_en else 101], align="left", first=480 if not is_en else 240
                )
                p.append(run(key, rpr(bold=True)))
                p.append(run(" " + block[len(key) :].strip(), rpr()))
                append(p)
            else:
                append(
                    paragraph(
                        patterns[118 if is_en else 98],
                        block,
                        first=240 if is_en else 480,
                        align="both",
                    )
                )
    section_break(1)
    blank(400)
    append(
        paragraph(patterns[124], "目 录", font="黑体", size=32, bold=True, align="center", first=0)
    )
    blank(400)
    toc_position = len(body)
    section_break(2)

    with ZipFile(ROOT / "deliverables/thesis_final.docx") as old:
        maths = E.fromstring(old.read("word/document.xml")).xpath("//m:oMath", namespaces=NS)
    equation_patterns = dict(
        zip(["scattering", "restoration", "psnr", "softplus"], maths, strict=True)
    )
    table_pattern = E.fromstring(package["word/document.xml"]).find(".//" + q("w:tbl"))
    drawing_pattern = patterns[4].find(".//" + q("wp:inline"))
    figure_titles = {
        "aod_original": "原始AOD-Net结构与恢复关系",
        "model_backbone": "多尺度注意力网络骨干结构",
        "data_counts": "ITS与SOTS样本及清晰原图数量",
        "data_split_flow": "清晰原图分组与数据用途划分",
        "web_architecture": "澄景系统总体架构",
        "system_architecture": "澄景系统总体架构",
        "final_neural_full_1440x900_v2": "正式Full模型的网页推理结果",
        "final_analysis_1440x900": "澄景实验分析页面",
        "quality_all": "完整SOTS测试的质量比较",
        "ablation": "消融与等参数对照结果",
        "paired_deltas": "Full相对各对照的配对差值",
        "curves_train_mse": "七个架构的真实训练MSE曲线",
        "curves_psnr": "全量验证PSNR记录",
        "curves_ssim": "全量验证RGB SSIM记录",
        "cost_neural": "神经模型的固定设备计算成本",
        "cost_dcp_cpu": "DCP在CPU上的重复计时分布",
    }

    def image_p(path, alt, chapter):
        if path.suffix == ".json":
            return native_figure(path, alt, chapter)
        counters[(chapter, "figure")] += 1
        number = f"{chapter}-{counters[(chapter, 'figure')]}"
        p = paragraph(
            patterns[139], align="center", first=0, before=120, after=60, line=240, keep=True
        )
        set_child(props_of(p), "w:spacing", before=120, after=60, line=240, lineRule="atLeast")
        with Image.open(path) as im:
            w, h = im.size
        # Fit the source aspect ratio; never resample or crop research pixels.
        width_pt = WIDTH / 20
        height_pt = width_pt * h / w
        if height_pt > 530:
            width_pt *= 530 / height_pt
            height_pt = 530
        inline = copy.deepcopy(drawing_pattern)
        cx, cy = round(width_pt * 12700), round(height_pt * 12700)
        inline.find(q("wp:extent")).attrib.update({"cx": str(cx), "cy": str(cy)})
        for ex in inline.xpath(".//a:xfrm/a:ext", namespaces=NS):
            ex.attrib.update({"cx": str(cx), "cy": str(cy)})
        img_id = len(figures) + 1
        prop = inline.find(q("wp:docPr"))
        prop.attrib.update({"id": str(100 + img_id), "name": f"Figure {number}", "descr": alt})
        for picprop in inline.xpath(".//pic:cNvPr", namespaces=NS):
            picprop.attrib.update({"id": str(100 + img_id), "name": f"Figure {number}"})
        rid = f"rIdSchoolImage{img_id}"
        dest = f"media/school_figure_{img_id:02d}{path.suffix.lower()}"
        rel = E.SubElement(relationships, q("rel:Relationship"))
        rel.attrib.update({"Id": rid, "Type": NS["r"] + "/image", "Target": dest})
        inline.find(".//" + q("a:blip")).set(q("r:embed"), rid)
        pp = run()
        drawing = element("w:drawing")
        drawing.append(inline)
        pp.append(drawing)
        p.append(pp)
        append(p)
        additions["word/" + dest] = path.read_bytes()
        ext = path.suffix.lower().lstrip(".")
        if types.find(f"ct:Default[@Extension='{ext}']", NS) is None:
            node = E.SubElement(types, q("ct:Default"))
            node.attrib.update(
                {"Extension": ext, "ContentType": "image/png" if ext == "png" else "image/jpeg"}
            )
        figure_title = figure_titles.get(path.stem, alt)
        if path.stem.startswith("qualitative_"):
            label = {"ordinary": "典型案例", "best": "最大改善案例", "worst": "最大退化案例"}
            subtype = {"full": "全图对照", "crop": "固定区域裁剪", "error": "固定色标绝对误差"}
            _, case, kind = path.stem.split("_")
            figure_title = label[case] + "的" + subtype[kind]
        caption(figure_title, number, "图")
        figures.append(
            {
                "number": number,
                "title": figure_title,
                "source": str(path.relative_to(ROOT)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "width_pt": width_pt,
                "height_pt": height_pt,
            }
        )

    def native_figure(path, alt, chapter):
        """Editable Word text over text-free geometry and original image bytes."""
        spec = json.loads(path.read_text())
        width, height = spec["width_pt"], spec["height_pt"]
        if width > WIDTH / 20 + 0.01 or height > 530:
            raise ValueError("Native figure would scale the 10.5pt labels")
        counters[(chapter, "figure")] += 1
        number = f"{chapter}-{counters[(chapter, 'figure')]}"
        p = paragraph(patterns[139], align="center", first=0, before=120, after=60, keep=True)
        set_child(props_of(p), "w:spacing", before=120, after=60, line=240, lineRule="atLeast")
        pict = E.SubElement(run(), q("w:pict"))
        group = E.SubElement(pict, q("v:group"), nsmap={k: NS[k] for k in ["v", "o", "w", "r"]})
        group.set(
            "style",
            f"left:0pt;top:0pt;margin-left:0pt;margin-top:0pt;width:{width}pt;height:{height}pt;mso-wrap-distance-left:0pt;mso-wrap-distance-right:0pt;mso-wrap-distance-top:0pt;mso-wrap-distance-bottom:0pt",
        )
        group.set("coordorigin", "0,0")
        group.set("coordsize", f"{width},{height}")
        group.set("id", f"SchoolNativeFigure{len(figures) + 1}")
        items = spec["items"]
        if "geometry_raster" in spec:
            items = [
                {
                    "kind": "image",
                    "x": 0,
                    "y": 0,
                    "w": width,
                    "h": height,
                    **spec["geometry_raster"],
                }
            ] + [item for item in items if item["kind"] in ["text", "image"]]
        for index, item in enumerate(items):
            kind = item["kind"]
            if kind in ["line", "polyline"]:
                shape = E.SubElement(group, q("v:shape"))
                shape.set("style", f"position:absolute;left:0;top:0;width:{width};height:{height}")
                shape.set("coordorigin", "0,0")
                shape.set("coordsize", f"{round(width * 1000)},{round(height * 1000)}")
                points = [f"{round(x * 1000)},{round(y * 1000)}" for x, y in item["points"]]
                shape.set("path", "m " + points[0] + " l " + ",".join(points[1:]) + " e")
                shape.set("filled", "f")
                shape.set("strokecolor", item.get("color", "#000000"))
                shape.set("strokeweight", f"{item.get('weight', 0.65)}pt")
                if item.get("arrow"):
                    E.SubElement(shape, q("v:stroke"), endarrow="block")
            else:
                shape = E.SubElement(group, q("v:oval" if kind == "circle" else "v:rect"))
                shape.set(
                    "style",
                    f"position:absolute;left:{item['x']};top:{item['y']};width:{item['w']};height:{item['h']}",
                )
                shape.set("stroked", "t" if kind == "rect" else "f")
                shape.set("filled", "t" if kind in ["rect", "circle"] else "f")
                shape.set("fillcolor", item.get("fill", "#ffffff"))
                shape.set("strokecolor", item.get("color", "#000000"))
                shape.set("strokeweight", "0.65pt")
            shape.set("id", f"SchoolFig{len(figures) + 1}Part{index}")
            if kind == "text":
                box = E.SubElement(shape, q("v:textbox"), inset="0,0,0,0")
                content = E.SubElement(box, q("w:txbxContent"))
                label = paragraph(
                    patterns[139],
                    item["text"],
                    size=21,
                    first=0,
                    align=item.get("align", "left"),
                    line=250,
                )
                set_child(props_of(label), "w:snapToGrid", val="0")
                # Legacy textbox importers may treat an explicit b=0 as bold.
                # The inherited body style is regular; omit the optional flags.
                for flag in label.xpath(".//w:b|.//w:bCs", namespaces=NS):
                    flag.getparent().remove(flag)
                content.append(label)
            elif kind == "image":
                source = (ROOT / item["source"]).resolve()
                if hashlib.sha256(source.read_bytes()).hexdigest() != item["sha256"]:
                    raise ValueError("Original qualitative pixels changed")
                rid = f"rIdSchoolNative{len(figures) + 1}_{index}"
                dest = f"media/native_{len(figures) + 1}_{index}{source.suffix.lower()}"
                rel = E.SubElement(relationships, q("rel:Relationship"))
                rel.attrib.update({"Id": rid, "Type": NS["r"] + "/image", "Target": dest})
                E.SubElement(shape, q("v:imagedata"), {q("r:id"): rid})
                additions["word/" + dest] = source.read_bytes()
                if types.find("ct:Default[@Extension='png']", NS) is None:
                    E.SubElement(types, q("ct:Default"), Extension="png", ContentType="image/png")
        p.append(pict.getparent())
        append(p)
        caption(spec["caption"], number, "图")
        figures.append(
            {
                "number": number,
                "title": spec["caption"],
                "source": str(path.relative_to(ROOT)),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "width_pt": width,
                "height_pt": height,
                "native_word_labels": True,
                "label_eastAsia": "宋体",
                "label_latin": "Times New Roman",
                "label_size_pt": 10.5,
            }
        )

    def table_p(rows, name, chapter):
        counters[(chapter, "table")] += 1
        number = f"{chapter}-{counters[(chapter, 'table')]}"
        rows = [[c.strip() for c in row.strip("|").split("|")] for row in rows]
        rows = [r for r in rows if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)]
        cols = len(rows[0])
        if any(len(r) != cols for r in rows):
            raise ValueError("Nonrectangular table")
        caption(name, number, "表")
        tbl = copy.deepcopy(table_pattern)
        for child in list(tbl):
            if child.tag == q("w:tr"):
                tbl.remove(child)
        pr = tbl.find(q("w:tblPr"))
        set_child(pr, "w:tblW", w=WIDTH, type="dxa")
        set_child(pr, "w:tblLayout", type="fixed")
        set_child(pr, "w:jc", val="center")
        borders = set_child(pr, "w:tblBorders")
        for edge in ["top", "bottom", "left", "right", "insideH", "insideV"]:
            set_child(
                borders,
                "w:" + edge,
                val="single" if edge in ["top", "bottom"] else "nil",
                sz=8 if edge in ["top", "bottom"] else 0,
            )
        grid = tbl.find(q("w:tblGrid"))
        for child in list(grid):
            grid.remove(child)
        fractions = {3: [0.25, 0.38, 0.37], 6: [0.23, 0.13, 0.14, 0.17, 0.14, 0.19]}.get(
            cols, [1 / cols] * cols
        )
        widths = [round(WIDTH * x) for x in fractions]
        widths[-1] += WIDTH - sum(widths)
        for width in widths:
            E.SubElement(grid, q("w:gridCol")).set(q("w:w"), str(width))
        for row_idx, cells in enumerate(rows):
            tr = element("w:tr")
            trpr = element("w:trPr")
            trpr.append(element("w:cantSplit"))
            if row_idx == 0:
                trpr.append(element("w:tblHeader"))
            tr.append(trpr)
            for col, value in enumerate(cells):
                tc = element("w:tc")
                tcpr = element("w:tcPr")
                set_child(tcpr, "w:tcW", w=widths[col], type="dxa")
                set_child(tcpr, "w:vAlign", val="center")
                if row_idx == 0:
                    cb = element("w:tcBorders")
                    set_child(cb, "w:bottom", val="single", sz=4)
                    tcpr.append(cb)
                tc.append(tcpr)
                p = paragraph(
                    patterns[139],
                    first=0,
                    align="center" if col else "left",
                    size=21,
                    before=40,
                    after=40,
                    line=300,
                    keep=row_idx < len(rows) - 1,
                )
                cited(p, value, size=21)
                tc.append(p)
                tr.append(tc)
            tbl.append(tr)
        append(tbl)
        blank(120)
        tables.append(
            {"number": number, "title": name, "rows": len(rows), "columns": cols, "values": rows}
        )

    chapter = 0
    table_title, pending, table_rows = "", [], []

    def flush():
        if pending:
            text_p(" ".join(pending))
            pending.clear()

    def flush_table():
        if table_rows:
            table_p(table_rows, table_title, chapter)
            table_rows.clear()

    for _path, content in chapters:
        for line in content.splitlines():
            if line.startswith("|"):
                flush()
                table_rows.append(line)
                continue
            flush_table()
            if not line.strip():
                flush()
                continue
            m = re.match(r"^(#{1,3})\s+(.+)$", line)
            if m:
                flush()
                level = len(m[1])
                if level == 1:
                    chapter = int(re.search(r"第(\d+)章", m[2])[1])
                heading(m[2], level)
            elif line.startswith("@@table:"):
                flush()
                table_title = line.split(":", 1)[1].strip()
            elif line.startswith("@@equation:"):
                flush()
                name = line.split(":", 1)[1].strip()
                counters[(chapter, "equation")] += 1
                number = f"{chapter}-{counters[(chapter, 'equation')]}"
                p = paragraph(patterns[139], first=0, align="left", before=80, after=80)
                tabs = set_child(props_of(p), "w:tabs")
                set_child(tabs, "w:tab", val="center", pos=WIDTH // 2)
                # More than one tab child is intentional.
                tabs.append(element("w:tab", val="right", pos=WIDTH))
                p.append(run("\t"))
                p.append(copy.deepcopy(equation_patterns[name]))
                p.append(run("\t（" + number + "）"))
                append(p)
                equations.append({"number": number, "name": name})
            elif line.startswith("!["):
                flush()
                m = re.fullmatch(r"!\[(.*?)\]\((.*?)\)", line)
                image_p((ROOT / m[2]).resolve(), m[1], chapter)
            else:
                pending.append(line.removeprefix("- "))
        flush()
        flush_table()

    heading("参考文献", 1, "references")
    for key, number in mapping.items():
        p = paragraph(patterns[176], f"[{number}] {refs[key]['display']}", align="left")
        set_child(props_of(p), "w:ind", left=480, hanging=480)
        append(p)
    heading("附 录", 1, "appendix")
    for title2, paragraphs in (
        json.loads((SOURCE / "back_matter.json").read_text())
        if (SOURCE / "back_matter.json").is_file()
        else [
            (
                "附录A  实验协议与结果追溯",
                [
                    "正式训练包含七个架构与42、123、2026三个种子，共21次独立运行，各80轮。训练与验证配对数分别为12,590和1,400，完整SOTS室内最终测试为500幅、50个清晰原图组；21个神经权重与DCP合计11,000条逐图记录。",
                    "数据清单位于data/manifests/manifest.jsonl，其SHA-256为f9bd6dca4ea34a8d80ac07fa7da62b2cd065a5fd9444f03ca43ee42434a23d71。最终冻结文件为docs/experiments/freeze.json，冻结身份为dehazelab-training-budget-20261012-v1-final-v1。",
                    "质量汇总、逐图结果及种子统计保存在reports/evaluation/dehazelab-training-budget-20261012-v1-final-v1下；固定设备成本记录为reports/evaluation/benchmark-dehazelab-training-budget-20261012-v1-final-v1.json。所有比较图依据这些文件生成，最终测试没有用于继续调参。",
                    "真实雾图无参考验证尚未完成，本稿不提供该实验的虚构结果。当前统计仅支持已报告的室内合成雾评价条件，不能外推为真实户外场景或下游识别任务已经通过验证。",
                ],
            ),
            (
                "附录B  系统与复现资料",
                [
                    "系统使用共享推理模块连接命令行、FastAPI和React。运行配置、数据清单、模型登记和SQLite任务状态共同标识一次处理。原始权重、当前环境与活动数据库保存在本地SSD，原始完整数据和归档根据项目存储契约保留。",
                    "学习说明、用户手册、部署手册、开发说明和接口文档分别位于docs/learning_guide.md、docs/user_manual.md、docs/deployment.md、docs/development.md和docs/api.md。系统浏览器、CPU命令行及API结果的一致性验收记录位于reports/verification。",
                    "迁移包提供完整数据、21次训练产物、数据库一致性快照和逐文件校验；Windows笔记本的硬件检测及新环境运行验收应独立进行，不能把原设备的延迟测量当作目标电脑的性能。",
                ],
            ),
        ]
    ):
        p = paragraph(
            patterns[138], title2, font="黑体", size=28, bold=True, first=0, align="left", keep=True
        )
        append(p)
        for value in paragraphs:
            text_p(value)
    heading("致 谢", 1)
    acknowledgments = (
        (SOURCE / "acknowledgments.txt").read_text().split("\n\n")
        if (SOURCE / "acknowledgments.txt").is_file()
        else [
            "感谢公开研究与开源社区提供可学习、可核查的技术资料。AOD-Net、暗通道先验、引导滤波、多尺度卷积及注意力机制的相关研究，为本课题建立模型与设计对照提供了基础；RESIDE及相关数据发布工作为配对训练和独立评价提供了数据条件。文中对所采用的方法与资料逐项注明出处。",
            "感谢PyTorch、FastAPI、React及相关开源工具的维护者。共享的研究资料和软件工具，使模型训练、结果核验与网页实现能够形成相互对应的工作流程。论文中的不足仍需在导师审阅和后续验证中继续修正。",
        ]
    )
    for value in acknowledgments:
        if value.strip():
            text_p(value.strip())
    # Fill the native TOC field cache without any lossy office save.
    toc_nodes = []
    for index, entry in enumerate(headings):
        level = entry["level"]
        p = paragraph(patterns[126 if level == 1 else 127], first=0, align="left")
        pr = props_of(p)
        set_child(pr, "w:ind", left=(level - 1) * 480, firstLine=0)
        tabs = set_child(pr, "w:tabs")
        tabs.append(element("w:tab", val="right", leader="dot", pos=WIDTH))
        if index == 0:
            field(p, ' TOC \\o "1-3" \\h \\z \\u ', "")
            p.remove(p[-1])  # relocate this outer end marker after all entries
        p.append(run(entry["text"] + "\t"))
        field(p, " PAGEREF " + entry["bookmark"] + " \\h ", page_cache.get(entry["text"], "1"))
        toc_nodes.append(p)
    last = run()
    last.append(element("w:fldChar", fldCharType="end"))
    toc_nodes[-1].append(last)
    for i, p in enumerate(toc_nodes):
        body.insert(toc_position + i, p)
    body.append(copy.deepcopy(sections[3]))
    package["word/document.xml"] = xml(doc)
    package["word/_rels/document.xml.rels"] = xml(relationships)
    package["[Content_Types].xml"] = xml(types)
    settings = E.fromstring(package["word/settings.xml"])
    set_child(settings, "w:updateFields", val="true")
    embedded_font_evidence = None
    if args.font_bundle:
        embedded_font_evidence = json.loads(args.font_bundle.read_text())
        font_table = E.fromstring(package["word/fontTable.xml"])
        font_rels = E.fromstring(package["word/_rels/fontTable.xml.rels"])
        for index, entry in enumerate(embedded_font_evidence["entries"]):
            data = Path(entry["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError("Validated embedded font source changed")
            font_node = font_table.find(f"w:font[@w:name='{entry['name']}']", NS)
            if font_node is None:
                font_node = element("w:font", name=entry["name"])
                font_table.append(font_node)
            tag = "w:embed" + entry["face"]
            for prior in font_node.findall(q(tag)):
                font_node.remove(prior)
            rid = f"rIdSubmissionFont{index + 1}"
            embed = E.SubElement(font_node, q(tag))
            embed.set(q("r:id"), rid)
            embed.set(q("w:fontKey"), entry["key"])
            embed.set(q("w:subsetted"), "true")
            rel = E.SubElement(font_rels, q("rel:Relationship"))
            rel.attrib.update(
                {"Id": rid, "Type": NS["r"] + "/font", "Target": "fonts/" + entry["filename"]}
            )
            package["word/fonts/" + entry["filename"]] = data
        package["word/fontTable.xml"] = xml(font_table)
        package["word/_rels/fontTable.xml.rels"] = xml(font_rels)
        set_child(settings, "w:embedTrueTypeFonts", val="true")
        set_child(settings, "w:saveSubsetFonts", val="true")
    package["word/settings.xml"] = xml(settings)
    # The template's TOC footer is a literal III; turn this one editable part
    # into a real PAGE field so multi-page TOCs continue Roman numbering.
    footer = E.fromstring(package["word/footer2.xml"])
    fp = footer.find(q("w:p"))
    for child in list(fp):
        if child.tag != q("w:pPr"):
            fp.remove(child)
    field(fp, " PAGE ", "III", size=18)
    package["word/footer2.xml"] = xml(footer)
    if args.font_bundle:
        # The reference's annotation explicitly requires 9pt Song page numbers;
        # its inherited Calibri in nested page-field textboxes contradicts it.
        # Correct both Choice and Fallback runs, preserving geometry and fields.
        for name in ["word/footer1.xml", "word/footer2.xml", "word/footer3.xml"]:
            page_footer = E.fromstring(package[name])
            for page_run in page_footer.xpath(".//w:r", namespaces=NS):
                props = page_run.find(q("w:rPr"))
                if props is None:
                    props = element("w:rPr")
                    page_run.insert(0, props)
                set_child(props, "w:rFonts", ascii="宋体", hAnsi="宋体", eastAsia="宋体", cs="宋体")
                set_child(props, "w:sz", val=18)
                set_child(props, "w:szCs", val=18)
            package[name] = xml(page_footer)
    core = E.fromstring(package["docProps/core.xml"])
    for ns, name, value in [
        ("http://purl.org/dc/elements/1.1/", "title", title),
        ("http://purl.org/dc/elements/1.1/", "creator", person["name"]),
    ]:
        node = core.find("{" + ns + "}" + name)
        if node is not None:
            node.text = value
    package["docProps/core.xml"] = xml(core)
    package.update(additions)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, "w", ZIP_DEFLATED, compresslevel=6) as z:
        for name, data in package.items():
            z.writestr(name, data)
    allowed = {
        "word/document.xml",
        "word/_rels/document.xml.rels",
        "[Content_Types].xml",
        "word/settings.xml",
        "word/footer2.xml",
        "docProps/core.xml",
    }
    if args.font_bundle:
        allowed.update(
            {
                "word/fontTable.xml",
                "word/_rels/fontTable.xml.rels",
                "word/footer1.xml",
                "word/footer3.xml",
            }
        )
    with ZipFile(TEMPLATE) as original:
        original_names = original.namelist()
        modified = [name for name in original.namelist() if original.read(name) != package[name]]
        if set(modified) - allowed:
            raise ValueError("Undeclared template part changed")
    assert len(doc.xpath("//w:sectPr", namespaces=NS)) == 4
    assert hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() == TEMPLATE_SHA
    receipt = {
        "output": str(args.output.resolve()),
        "template_sha256": TEMPLATE_SHA,
        "modified_template_parts": modified,
        "preserved_template_parts": [n for n in original_names if n not in modified],
        "added_package_parts": sorted(set(package) - set(original_names)),
        "references": [{"key": k, "number": v, **refs[k]} for k, v in mapping.items()],
        "headings": headings,
        "figures": figures,
        "tables": tables,
        "equations": equations,
        "body_count": {p.name: body_count(text) for p, text in chapters},
        "source_hashes": {
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p, _ in chapters
        },
        "embedded_font_evidence": embedded_font_evidence,
        "font_preview_limit": "Native Windows Word engine unavailable; exact supplied faces are embedded when a validated font bundle is used. Renderer font identities must be checked from the actual PDF.",
        "research_complete": False,
    }
    receipt["substantive_body_count"] = sum(receipt["body_count"].values())
    (QA / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2))
    print(
        json.dumps(
            {
                "output": str(args.output),
                "words": receipt["substantive_body_count"],
                "headings": len(headings),
                "figures": len(figures),
                "tables": len(tables),
                "references": len(mapping),
                "equations": len(equations),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
