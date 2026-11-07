"""Audit the school-format revision against its template and frozen results."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pdfplumber
from lxml import etree as E

ROOT = Path(__file__).resolve().parents[1]
QA = ROOT / "reports/qa/school_submission_20261021"
NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "v": "urn:schemas-microsoft-com:vml",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}
W = "{" + NS["w"] + "}"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize(text):
    return re.sub(r"\s+", "", text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--render", type=Path, required=True)
    args = parser.parse_args()
    docx = ROOT / "deliverables/论文初稿_提交格式修订_20261021.docx"
    template = ROOT / "reports/source_materials/school_thesis_format_20261021.docx"
    pdf = args.render / (docx.stem + ".pdf")
    build = json.loads((QA / "build_receipt.json").read_text())
    assert digest(template) == "a520a181a14ff629ef797887d65ab80f09c70a80ea9ee120f78ec5a8232fe182"
    assert (
        digest(ROOT / "deliverables/论文初稿_学校格式_20261021.docx")
        == "2bf7f6011f4cfca9476cc4fecb267fd49256e2d0ec8b65488651cda53ba9685d"
    )
    allowed = {
        "word/document.xml",
        "word/_rels/document.xml.rels",
        "[Content_Types].xml",
        "word/settings.xml",
        "word/footer1.xml",
        "word/footer2.xml",
        "word/footer3.xml",
        "word/fontTable.xml",
        "word/_rels/fontTable.xml.rels",
        "docProps/core.xml",
    }
    with ZipFile(template) as original, ZipFile(docx) as final:
        changed = [n for n in original.namelist() if original.read(n) != final.read(n)]
        assert set(changed) <= allowed
        before = E.fromstring(original.read("word/document.xml"))
        after = E.fromstring(final.read("word/document.xml"))
        a, b = before.findall(".//w:sectPr", NS), after.findall(".//w:sectPr", NS)
        assert len(a) == len(b) == 4
        for x, y in zip(a, b, strict=True):
            for name in ["pgSz", "pgMar", "cols", "docGrid", "headerReference", "footerReference"]:
                assert [dict(n.attrib) for n in x.findall(W + name)] == [
                    dict(n.attrib) for n in y.findall(W + name)
                ]
        assert len(after.findall(".//m:oMath", NS)) == 4
        assert not after.findall(".//w:footnoteReference", NS)
        assert len(after.findall(".//v:group", NS)) == 7
        label_count = 0
        for group in after.findall(".//v:group", NS):
            for run in group.findall(".//w:txbxContent/w:p/w:r", NS):
                rp = run.find(W + "rPr")
                assert rp.find(W + "sz").get(W + "val") == "21"
                fonts = rp.find(W + "rFonts")
                assert (
                    fonts.get(W + "eastAsia") == "宋体"
                    and fonts.get(W + "ascii") == "Times New Roman"
                )
                label_count += 1
        for footer in ["word/footer1.xml", "word/footer2.xml", "word/footer3.xml"]:
            x = E.fromstring(final.read(footer))
            for run in x.findall(".//w:r", NS):
                assert run.find("w:rPr/w:rFonts", NS).get(W + "ascii") == "宋体"
                assert run.find("w:rPr/w:sz", NS).get(W + "val") == "18"
        for entry in build["embedded_font_evidence"]["entries"]:
            assert (
                hashlib.sha256(final.read("word/fonts/" + entry["filename"])).hexdigest()
                == entry["sha256"]
            )
            assert entry["fsType"] in [0, 8]
        for figure in build["figures"]:
            if figure.get("native_word_labels"):
                spec = json.loads((ROOT / figure["source"]).read_text())
                for item in spec["items"]:
                    if item["kind"] == "image":
                        assert any(
                            hashlib.sha256(final.read(n)).hexdigest() == item["sha256"]
                            for n in final.namelist()
                            if n.startswith("word/media/native_")
                        )
        for tbl in after.findall("./w:body/w:tbl", NS):
            borders = tbl.find("w:tblPr/w:tblBorders", NS)
            for name in ["left", "right", "insideH", "insideV"]:
                assert borders.find(W + name).get(W + "val") in ["nil", "none"]
            assert all(
                row.find("w:trPr/w:cantSplit", NS) is not None for row in tbl.findall("w:tr", NS)
            )
    base = (
        ROOT / "reports/figures/final/dehazelab-training-budget-20261012-v1-final-v1/quantitative"
    )

    def rows(filename):
        with (base / filename).open(newline="") as f:
            return list(csv.DictReader(f))

    quality = rows("quality_summary.csv")
    assert [row[0] for row in build["tables"][0]["values"][1:]] == [
        "AOD-Net",
        "B0",
        "Full",
        "-M",
        "-C",
        "-S",
        "dilation111",
        "DCP",
    ]
    for row, record in zip(build["tables"][0]["values"][1:], quality, strict=True):
        expected = [f"{float(record['psnr_mean']):.3f}", f"{float(record['ssim_mean']):.4f}"]
        if record["psnr_std_ddof1"]:
            expected[0] += f" ± {float(record['psnr_std_ddof1']):.3f}"
            expected[1] += f" ± {float(record['ssim_std_ddof1']):.4f}"
        assert row[1:] == expected
    paired = rows("paired_seed_delta_points.csv")
    for row, name in zip(
        build["tables"][1]["values"][1:],
        ["b0", "without_m", "without_c", "without_s", "dilation111"],
        strict=True,
    ):
        values = [
            float(r["paired_mean_delta"])
            for r in paired
            if r["contrast"] == "full-minus-" + name and r["metric"] == "psnr"
        ]
        assert row[1] == f"{np.mean(values):.3f} ± {np.std(values, ddof=1):.3f}"
        assert row[2] == " / ".join(f"{v:.3f}" for v in values)
    benchmark = rows("benchmark_summary.csv")
    for row, record in zip(build["tables"][2]["values"][1:], benchmark, strict=True):
        expected = [
            record["parameters"],
            f"{float(record['convolution_macs']) / 1e9:.3f}"
            if record["convolution_macs"]
            else "不适用",
            f"{float(record['median_seconds']) * 1000:.3f}",
            f"{float(record['p95_seconds']) * 1000:.3f}",
            f"{float(record['peak_allocated_cuda_bytes']) / 1048576:.2f}"
            if record["peak_allocated_cuda_bytes"]
            else "不适用",
        ]
        assert row[1:] == expected
    frozen = json.loads((ROOT / "reports/verification/final_results_audit.json").read_text())[
        "strict_source_file_sha256"
    ]
    assert all(digest(Path(path)) == expected for path, expected in frozen.items())
    with pdfplumber.open(pdf) as document:
        pages = [
            normalize(p.extract_text(x_tolerance=2, y_tolerance=3) or "") for p in document.pages
        ]
        first = max(i + 1 for i, t in enumerate(pages) if "第1章引言" in t)
        targets = {
            h["text"]: max(i + 1 for i, t in enumerate(pages) if normalize(h["text"]) in t)
            - first
            + 1
            for h in build["headings"]
        }
        (QA / "page_cache_final.json").write_text(json.dumps(targets, ensure_ascii=False, indent=2))
        toc = pages[first - 2]
        assert all(
            normalize(name) + str(value) in re.sub(r"\.{2,}|[．·…]+", "", toc)
            for name, value in targets.items()
        ), "TOC cache needs rebuilding"
        fonts = sorted(
            set(c["fontname"].split("+", 1)[-1] for p in document.pages for c in p.chars)
        )
        assert all(
            any(face in name for name in fonts)
            for face in ["SimSun", "SimHei", "TimesNewRoman", "STXingkai", "STZhongsong", "LiSu"]
        )
        image_bounds = []
        for i, page in enumerate(document.pages, 1):
            for image in page.images:
                assert image["x0"] >= 73.2 and image["x1"] <= 522.2, (i, image["x0"], image["x1"])
                assert image["bottom"] <= 780, (i, image["bottom"])
                image_bounds.append(
                    dict(
                        page=i,
                        x0=image["x0"],
                        x1=image["x1"],
                        top=image["top"],
                        bottom=image["bottom"],
                    )
                )
        assert all(
            normalize((document.pages[i].extract_text() or "").splitlines()[-1])
            == str(i - first + 2)
            for i in range(first - 1, len(document.pages))
        )
    result = dict(
        status="passed_automated_local_format_and_data",
        docx=str(docx),
        docx_sha256=digest(docx),
        pdf_sha256=digest(pdf),
        pdf_pages=len(pages),
        substantive_body_count=sum(build["body_count"].values()),
        modified_template_parts=changed,
        preserved_original_parts=True,
        section_geometry_equal=True,
        native_word_label_runs=label_count,
        native_label_size_pt=10.5,
        toc_targets=targets,
        reference_count=len(build["references"]),
        frozen_source_files_unchanged=len(frozen),
        tables_match_frozen_csv=True,
        pdf_fonts=fonts,
        image_bounds=image_bounds,
        native_windows_word_verified=False,
        official_school_acceptance=False,
        visual_review_pending=True,
    )
    (QA / "automated_audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        json.dumps(
            {
                k: result[k]
                for k in [
                    "status",
                    "pdf_pages",
                    "substantive_body_count",
                    "native_word_label_runs",
                    "frozen_source_files_unchanged",
                ]
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
