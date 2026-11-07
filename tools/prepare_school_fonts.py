"""Validate font identities and prepare document-scoped embedded font subsets.

Never rename a fallback face or install project fonts globally. Font binaries
remain in the bounded SSD authoring cache; only document embedding is exported.
"""

import argparse
import hashlib
import io
import json
import shutil
import uuid
from pathlib import Path
from zipfile import ZipFile

from fontTools import subset
from fontTools.ttLib import TTFont
from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/school_submission_20261021")
OUT = CACHE / "font_bundle"
FONTS = CACHE / "document_fonts"
QA = ROOT / "reports/qa/school_submission_20261021"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--document", type=Path, default=ROOT / "deliverables/论文初稿_提交格式修订_20261021.docx"
    )
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    FONTS.mkdir(exist_ok=True)
    docx = args.document
    with ZipFile(docx) as z:
        document = E.fromstring(z.read("word/document.xml"))
        text = "".join(document.itertext())
    required_chinese = {ord(c) for c in text if 0x2E80 <= ord(c) <= 0xFFEF}
    # Space glyphs are essential: omitting them from embedded subsets makes
    # some Office importers use .notdef advances, widening every English word.
    required_all = {ord(c) for c in text if c not in "\n\r\t"} | {32, 160, 0x3000}
    entries = []
    coverage = []

    def prepare(name, face, data, source, face_number=0):
        font = TTFont(io.BytesIO(data), fontNumber=face_number, recalcTimestamp=False)
        families = sorted(set(n.toUnicode() for n in font["name"].names if n.nameID == 1))
        if name not in families:
            raise ValueError(f"The source is not the requested font family: {name}")
        cmap = font.getBestCmap()
        permission = font["OS/2"].fsType
        if permission & 2 or permission & 4 and not permission & 8:
            raise ValueError(f"Font does not permit editable document embedding: {name}")
        # Load actual outline tables: a partial HTTP response cannot pass.
        font.getGlyphSet()
        if any(v.offset + v.length > len(data) for v in font.reader.tables.values()):
            raise ValueError("Truncated font source")
        needed = required_chinese if name in ["宋体", "黑体"] else required_all
        missing = needed - set(cmap)
        coverage.append(
            dict(
                name=name,
                face=face,
                original_families=families,
                available_characters=len(cmap),
                missing_chinese="".join(chr(v) for v in sorted(missing) if 0x3400 <= v <= 0x9FFF),
                missing_other_codepoints=[hex(v) for v in sorted(missing) if v < 0x2E80],
                fsType=permission,
                source=source,
                source_sha256=hashlib.sha256(data).hexdigest(),
            )
        )
        # Subsetting retains font identity, copyright and permission metadata.
        options = subset.Options()
        options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 13, 14]
        options.name_legacy = True
        options.name_languages = ["*"]
        options.recalc_timestamp = False
        if not permission & 0x100:
            sub = subset.Subsetter(options=options)
            sub.populate(unicodes=required_all & set(cmap))
            sub.subset(font)
        raw = io.BytesIO()
        font.save(raw)
        payload = raw.getvalue()
        guid = uuid.UUID(hashlib.sha256(payload).hexdigest()[:32])
        key = guid.bytes[::-1]
        encoded = bytearray(payload)
        for i in range(32):
            encoded[i] ^= key[i % 16]
        filename = f"submission_{len(entries) + 1:02d}.odttf"
        (OUT / filename).write_bytes(encoded)
        entries.append(
            dict(
                name=name,
                face=face,
                file=str(OUT / filename),
                filename=filename,
                key="{" + str(guid).upper() + "}",
                sha256=hashlib.sha256(encoded).hexdigest(),
                font_payload_sha256=hashlib.sha256(payload).hexdigest(),
                fsType=permission,
                families=families,
            )
        )

    for name, filename, source in [
        (
            "宋体",
            "simsun.ttc",
            "https://raw.githubusercontent.com/jiaxiaochu/font/master/simsun.ttc",
        ),
        (
            "黑体",
            "simhei.ttf",
            "https://raw.githubusercontent.com/ZongwuWang/MatplotlibChineseFonts/master/SimHei.ttf",
        ),
    ]:
        data = (CACHE / filename).read_bytes()
        prepare(name, "Regular", data, source)
        shutil.copyfile(CACHE / filename, FONTS / filename)
    for face, filename in [
        ("Regular", "Times.TTF"),
        ("Bold", "Timesbd.TTF"),
        ("Italic", "Timesi.TTF"),
        ("BoldItalic", "Timesbi.TTF"),
    ]:
        path = CACHE / "times_core" / filename
        prepare(
            "Times New Roman",
            face,
            path.read_bytes(),
            "https://netix.dl.sourceforge.net/project/corefonts/the%20fonts/final/times32.exe",
        )
        shutil.copyfile(path, FONTS / filename)
    # Recover the original cover faces, whose embedded subsets cover the
    # exact school name, cohort and document type used in this template.
    with ZipFile(ROOT / "reports/source_materials/school_thesis_format_20261021.docx") as z:
        relationships = {
            n.get("Id"): n.get("Target")
            for n in E.fromstring(z.read("word/_rels/fontTable.xml.rels"))
        }
        for node in E.fromstring(z.read("word/fontTable.xml")):
            name = node.get(W + "name")
            if name not in ["华文行楷", "华文中宋", "隶书"]:
                continue
            embedded = node.find(W + "embedRegular")
            data = bytearray(z.read("word/" + relationships[embedded.get(R + "id")]))
            key = uuid.UUID(embedded.get(W + "fontKey")).bytes[::-1]
            for i in range(32):
                data[i] ^= key[i % 16]
            font = TTFont(io.BytesIO(data))
            expected = {"华文行楷": "吉林外国语大学", "华文中宋": "2027届", "隶书": "本科毕业设计"}[
                name
            ]
            if set(map(ord, expected)) - set(font.getBestCmap()):
                raise ValueError("Original cover subset does not cover actual text")
            (FONTS / f"cover_{name}.ttf").write_bytes(data)
            coverage.append(
                dict(
                    name=name,
                    source="retained school template",
                    fsType=font["OS/2"].fsType,
                    actual_cover_text=expected,
                    actual_cover_coverage_complete=True,
                )
            )
    if any(c.get("missing_chinese") for c in coverage if c["name"] in ["宋体", "黑体"]):
        raise ValueError("A Chinese font misses required thesis characters")
    report = dict(
        entries=entries,
        coverage=coverage,
        directory=str(FONTS),
        installed_globally=False,
        use="document-scoped rendering and editable document embedding only; original font names/copyright and permissions preserved; repository code licenses are not asserted as font licenses",
        rights_reference="https://learn.microsoft.com/en-us/typography/fonts/font-faq#document-embedding",
    )
    (QA / "font_embedding.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    config = f"""<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig><include ignore_missing="yes">/etc/fonts/fonts.conf</include><dir>{FONTS}</dir><cachedir>/tmp/school-font-cache</cachedir></fontconfig>"""
    (QA / "fontconfig.xml").write_text(config)
    print(
        json.dumps(
            dict(
                embedded_faces=len(entries),
                exact_chinese_character_coverage=True,
                exact_cover_coverage=True,
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
