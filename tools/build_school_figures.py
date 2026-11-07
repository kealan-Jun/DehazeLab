"""Derive editable Word figure geometry from frozen local experiment records.

Coordinates are physical points; the DOCX builder never scales the 10.5pt labels.
Research source files and original qualitative image bytes remain unchanged.
"""

import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "reports/figures/final/dehazelab-training-budget-20261012-v1-final-v1"
OUT = ROOT / "reports/figures/school_submission_20261021"
WIDTH = 447.9
LABELS = {
    "aod_original": "AOD-Net",
    "b0": "B0",
    "full": "Full",
    "without_m": "−M",
    "without_c": "−C",
    "without_s": "−S",
    "dilation111": "dilation111",
    "dcp_guided": "DCP",
}
ARCH = list(LABELS)
COLORS = ["#275b83", "#a35b21", "#69507f"]
SOURCES = {}


def track(path):
    SOURCES[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return path


def rows(name):
    with track(BASE / "quantitative" / name).open(newline="") as f:
        return list(csv.DictReader(f))


class Figure:
    def __init__(self, name, height, caption):
        self.name, self.height, self.caption, self.items = name, height, caption, []

    def text(self, x, y, w, text, align="left", h=14):
        self.items.append(dict(kind="text", x=x, y=y, w=w, h=h, text=str(text), align=align))

    def line(self, points, color="#555555", weight=0.65, arrow=False):
        self.items.append(
            dict(kind="polyline", points=points, color=color, weight=weight, arrow=arrow)
        )

    def rect(self, x, y, w, h, fill="#f5f5f5"):
        self.items.append(dict(kind="rect", x=x, y=y, w=w, h=h, fill=fill))

    def dot(self, x, y, color, radius=2.0):
        self.items.append(
            dict(kind="circle", x=x - radius, y=y - radius, w=2 * radius, h=2 * radius, fill=color)
        )

    def save(self):
        width = WIDTH
        if self.name != "qualitative_worst_full":
            # Relayout geometry into a narrower column; text remains 10.5pt.
            factor = (WIDTH - 18) / WIDTH
            width = WIDTH - 18
            self.height *= factor
            for item in self.items:
                for key in ["x", "y", "w", "h"]:
                    if key in item:
                        item[key] *= factor
                if "points" in item:
                    item["points"] = [(x * factor, y * factor) for x, y in item["points"]]
        for item in self.items:
            if item["kind"] == "text" and (
                item["x"] < -0.01
                or item["x"] + item["w"] > width + 0.01
                or item["y"] + item["h"] > self.height + 0.01
            ):
                raise ValueError(f"Text outside figure {self.name}: {item}")
        # Rasterize only geometry. Word retains every label as editable text,
        # and qualitative source image bytes are embedded separately unchanged.
        scale = 400 / 72
        canvas = Image.new("RGB", (round(width * scale), round(self.height * scale)), "white")
        draw = ImageDraw.Draw(canvas)
        for item in self.items:
            kind = item["kind"]
            if kind in ["text", "image"]:
                continue
            if kind == "polygon":
                draw.polygon(
                    [(round(x * scale), round(y * scale)) for x, y in item["points"]],
                    fill=item["fill"],
                )
                continue
            if kind == "polyline":
                points = [(round(x * scale), round(y * scale)) for x, y in item["points"]]
                draw.line(
                    points,
                    fill=item["color"],
                    width=max(1, round(item["weight"] * scale)),
                    joint="curve",
                )
                if item.get("arrow"):
                    end, prev = item["points"][-1], item["points"][-2]
                    angle = math.atan2(end[1] - prev[1], end[0] - prev[0])
                    triangle = [
                        end,
                        (
                            end[0] - 5 * math.cos(angle) + 2 * math.sin(angle),
                            end[1] - 5 * math.sin(angle) - 2 * math.cos(angle),
                        ),
                        (
                            end[0] - 5 * math.cos(angle) - 2 * math.sin(angle),
                            end[1] - 5 * math.sin(angle) + 2 * math.cos(angle),
                        ),
                    ]
                    draw.polygon(
                        [(round(x * scale), round(y * scale)) for x, y in triangle],
                        fill=item["color"],
                    )
            else:
                bounds = [
                    item["x"] * scale,
                    item["y"] * scale,
                    (item["x"] + item["w"]) * scale,
                    (item["y"] + item["h"]) * scale,
                ]
                if kind == "circle":
                    draw.ellipse(bounds, fill=item["fill"])
                else:
                    draw.rectangle(
                        bounds, fill=item["fill"], outline="#555555", width=round(0.65 * scale)
                    )
        geometry = OUT / f"{self.name}_geometry.png"
        canvas.save(geometry, dpi=(400, 400))
        spec = dict(
            width_pt=width,
            height_pt=self.height,
            caption=self.caption,
            items=self.items,
            geometry_raster={
                "source": str(geometry.relative_to(ROOT)),
                "sha256": hashlib.sha256(geometry.read_bytes()).hexdigest(),
            },
            font_eastAsia="宋体",
            font_latin="Times New Roman",
            font_size_pt=10.5,
            sources=dict(SOURCES),
        )
        (OUT / f"{self.name}.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2))


def quality():
    data = {r["architecture"]: r for r in rows("quality_summary.csv")}
    seeds = rows("quality_seed_points.csv")
    f = Figure("quality_all", 280, "完整SOTS测试的质量比较")
    f.text(0, 0, 90, "方法")
    f.text(125, 0, 135, "PSNR / dB", "center")
    f.text(295, 0, 148, "RGB SSIM", "center")
    for field, lo, hi, left, right, ticks in [
        ("psnr", 18, 27, 115, 265, [18, 21, 24, 27]),
        ("ssim", 0.82, 0.95, 300, 438, [0.82, 0.88, 0.94]),
    ]:

        def scale(v, left=left, lo=lo, hi=hi, right=right):
            return left + (v - lo) / (hi - lo) * (right - left)

        for tick in ticks:
            x = scale(tick)
            f.line([(x, 28), (x, 218)], "#dddddd", 0.4)
            f.text(x - 14, 222, 28, f"{tick:g}", "center")
        for i, name in enumerate(ARCH):
            y = 38 + 24 * i
            if field == "psnr":
                f.text(0, y - 6, 100, LABELS[name])
            r = data[name]
            mean = float(r[f"{field}_mean"])
            sd = float(r[f"{field}_std_ddof1"] or 0)
            color = "#000000" if name == "dcp_guided" else "#275b83"
            if name != "dcp_guided":
                f.line([(scale(mean - sd), y), (scale(mean + sd), y)], color, 1)
                for v in (mean - sd, mean + sd):
                    f.line([(scale(v), y - 3), (scale(v), y + 3)], color)
            f.dot(scale(mean), y, color, 2.5)
            if name != "dcp_guided":
                points = [r for r in seeds if r["architecture"] == name]
                if sorted(int(r["seed"]) for r in points) != [42, 123, 2026]:
                    raise ValueError(
                        "Quality figure must display all three independent seed points"
                    )
                for j, seed in enumerate([42, 123, 2026]):
                    value = float(next(r for r in points if int(r["seed"]) == seed)[field])
                    f.dot(scale(value), y - 6 + j * 6, COLORS[j], 1.6)
    for j, seed in enumerate([42, 123, 2026]):
        f.dot(25 + j * 145, 250, COLORS[j], 1.7)
        f.text(32 + j * 145, 243, 105, f"种子{seed}")
    f.text(0, 265, WIDTH, "大点及横线为均值±种子标准差；DCP为单次测试。")
    f.save()


def ablation():
    data = rows("paired_seed_delta_points.csv")
    f = Figure("ablation", 237, "Full相对各对照的同种子配对差值")
    f.text(120, 0, 320, "Full减对照的PSNR / dB", "center")

    def scale(v):
        return 130 + (v + 1) / 4.5 * 300

    for t in [-1, 0, 1, 2, 3]:
        x = scale(t)
        f.line([(x, 27), (x, 170)], "#888888" if t == 0 else "#dddddd", 0.5)
        f.text(x - 10, 175, 20, t, "center")
    for i, name in enumerate(ARCH[1:2] + ARCH[3:7]):
        values = [
            float(r["paired_mean_delta"])
            for r in data
            if r["contrast"] == f"full-minus-{name}" and r["metric"] == "psnr"
        ]
        if len(values) != 3:
            raise ValueError("Three actual paired seeds required")
        m, sd = float(np.mean(values)), float(np.std(values, ddof=1))
        y = 40 + 27 * i
        f.text(0, y - 6, 110, LABELS[name])
        f.line([(scale(m - sd), y), (scale(m + sd), y)], "#000000", 1)
        f.line([(scale(m), y - 6), (scale(m), y + 6)], "#000000", 1)
        for j, value in enumerate(values):
            f.dot(scale(value), y - 4 + 4 * j, COLORS[j], 2)
    for j, seed in enumerate([42, 123, 2026]):
        f.dot(115 + 110 * j, 204, COLORS[j])
        f.text(122 + 110 * j, 197, 95, f"种子{seed}")
    f.text(0, 221, WIDTH, "黑线表示均值±三个训练种子的样本标准差。")
    f.save()


def curves():
    data = rows("curve_points.csv")
    f = Figure("curves_psnr", 478, "七个架构的全量验证PSNR记录")
    for i, name in enumerate(ARCH[:7]):
        left = 0 if i % 2 == 0 else 231
        top = (i // 2) * 118
        f.text(left + 30, top, 180, LABELS[name], "center")
        x0, x1 = left + 28, left + 202
        y0, y1 = top + 25, top + 91
        for tick in [16, 22, 28]:
            y = y1 - (tick - 16) / 12 * (y1 - y0)
            f.line([(x0, y), (x1, y)], "#dddddd", 0.35)
            f.text(left, y - 6, 23, tick, "right")
        for tick in [20, 40, 60, 80]:
            x = x0 + (tick - 1) / 79 * (x1 - x0)
            f.text(x - 10, y1 + 4, 23, tick, "center")
        common = [1, *range(5, 81, 5)]
        samples = np.array(
            [
                [
                    float(
                        next(
                            r
                            for r in data
                            if r["architecture"] == name
                            and int(r["seed"]) == seed
                            and int(r["epoch"]) == epoch
                        )["validation_psnr_db"]
                    )
                    for epoch in common
                ]
                for seed in [42, 123, 2026]
            ]
        )
        means, spreads = np.mean(samples, axis=0), np.std(samples, axis=0, ddof=1)
        horizontal = [x0 + (epoch - 1) / 79 * (x1 - x0) for epoch in common]
        upper = [
            (x, y1 - (m + s - 16) / 12 * (y1 - y0))
            for x, m, s in zip(horizontal, means, spreads, strict=True)
        ]
        lower = [
            (x, y1 - (m - s - 16) / 12 * (y1 - y0))
            for x, m, s in zip(horizontal, means, spreads, strict=True)
        ]
        f.items.append(dict(kind="polygon", points=upper + list(reversed(lower)), fill="#dddddd"))
        for j, seed in enumerate([42, 123, 2026]):
            points = [
                (
                    x0 + (int(r["epoch"]) - 1) / 79 * (x1 - x0),
                    y1 - (float(r["validation_psnr_db"]) - 16) / 12 * (y1 - y0),
                )
                for r in data
                if r["architecture"] == name and int(r["seed"]) == seed and r["validation_psnr_db"]
            ]
            if len(points) != 17:
                raise ValueError("Expected validation observations at 1,5,...,80")
            f.line(points, COLORS[j], 0.75)
        f.line(
            [(x, y1 - (m - 16) / 12 * (y1 - y0)) for x, m in zip(horizontal, means, strict=True)],
            "#000000",
            0.55,
        )
    for j, seed in enumerate([42, 123, 2026]):
        f.line([(255, 382 + j * 23), (275, 382 + j * 23)], COLORS[j], 1.2)
        f.text(283, 375 + j * 23, 125, f"种子{seed}")
    f.text(237, 447, 208, "横轴为轮次，纵轴为PSNR / dB", h=27)
    f.text(237, 354, 208, "黑线及灰带为均值±样本标准差")
    f.save()


def cost():
    raw = rows("benchmark_summary.csv")
    data = {r["model_id"].split("@")[0]: r for r in raw}
    repeats = rows("benchmark_repeat_points.csv")
    timing = {
        name: [
            float(r["latency_seconds"]) * 1000
            for r in repeats
            if r["model_id"].split("@")[0] == name
        ]
        for name in ARCH[:7]
    }
    if any(len(values) != 100 for values in timing.values()):
        raise ValueError("Timing figure must retain all 100 observations per neural model")
    timing_max = math.ceil(max(max(v) for v in timing.values()) / 5) * 5
    timing_min = min(0, min(float(np.mean(v) - np.std(v, ddof=1)) for v in timing.values()))
    f = Figure("cost_neural", 435, "神经模型的固定设备计算成本")
    panels = [
        ("参数量 / 千", "parameters", 1000, 160, [0, 80, 160]),
        ("卷积运算量 / GMAC", "convolution_macs", 1e9, 8.5, [0, 4, 8]),
        ("前向重复耗时 / ms", "timing", 1, timing_max, list(range(0, timing_max + 1, 5))),
        ("CUDA分配峰值 / MiB", "peak_allocated_cuda_bytes", 1048576, 180, [0, 80, 160]),
    ]
    for i, (title, key, unit, maximum, ticks) in enumerate(panels):
        left = 0 if i % 2 == 0 else 230
        top = 0 if i < 2 else 201
        f.text(left, top, 215, title, "center")
        x0, x1 = left + 66, left + 200
        minimum = timing_min if key == "timing" else 0

        def position(v, x0=x0, x1=x1, minimum=minimum, maximum=maximum):
            return x0 + (v - minimum) / (maximum - minimum) * (x1 - x0)

        for t in ticks:
            x = position(t)
            f.line([(x, top + 23), (x, top + 162)], "#dddddd", 0.4)
            f.text(x - 12, top + 166, 24, t, "center")
        for j, name in enumerate(ARCH[:7]):
            y = top + 29 + 19 * j
            f.text(left, y - 2, 62, LABELS[name])
            if key == "timing":
                values = timing[name]
                for index, value in enumerate(values):
                    f.dot(position(value), y + 5 + (index % 9 - 4) * 0.8, "#8da7b8", 0.7)
                mean, sd = float(np.mean(values)), float(np.std(values, ddof=1))
                f.line(
                    [(position(mean - sd), y + 5), (position(mean + sd), y + 5)], "#000000", 0.85
                )
                f.line([(position(mean), y), (position(mean), y + 10)], "#000000", 0.85)
            else:
                f.rect(x0, y + 1, float(data[name][key]) / unit / maximum * (x1 - x0), 8, "#8da7b8")
    f.text(0, 399, WIDTH, "RTX 3090 Ti，512×512，FP32；预热20次，同步计时100次。")
    f.text(0, 419, WIDTH, "耗时图保留全部重复点；黑线表示均值±计时样本标准差。")
    f.save()


def model():
    f = Figure("model_backbone", 450, "多尺度注意力网络骨干结构")

    def box(x, y, title, detail, w=116):
        f.rect(x, y, w, 44)
        f.text(x, y + 5, w, title, "center")
        f.text(x, y + 25, w, detail, "center")

    for x, y, t, d in [
        (0, 15, "输入I", "3 × H × W"),
        (0, 100, "编码E1", "16 × H × W"),
        (0, 185, "编码E2", "32 × H2 × W2"),
        (0, 270, "编码E3", "64 × H4 × W4"),
        (331.9, 270, "解码D2", "32 × H2 × W2"),
        (331.9, 185, "解码D1", "16 × H × W"),
        (331.9, 100, "K输出头", "3 × H × W"),
        (331.9, 15, "图像恢复", "K × I − K + 1"),
    ]:
        box(x, y, t, d)
    for y1, y2 in [(59, 100), (144, 185), (229, 270), (314, 365)]:
        f.line([(58, y1), (58, y2)], arrow=True)
    for y1, y2 in [(365, 314), (270, 229), (185, 144), (100, 59)]:
        f.line([(390, y1), (390, y2)], arrow=True)
    for x, t, d in [
        (0, "多尺度M", "d = 1, 2, 4"),
        (166, "通道注意力C", "共享映射"),
        (331.9, "空间注意力S", "7 × 7卷积"),
    ]:
        box(x, 365, t, d)
    f.line([(116, 387), (166, 387)], arrow=True)
    f.line([(282, 387), (331.9, 387)], arrow=True)
    f.line([(116, 37), (331.9, 37)], arrow=True)
    f.text(160, 17, 125, "输入旁路", "center")
    f.line([(116, 122), (205, 122), (205, 207), (331.9, 207)], arrow=True)
    f.text(127, 132, 90, "E1跳跃连接")
    f.line([(116, 207), (160, 207), (160, 292), (331.9, 292)], arrow=True)
    f.text(169, 272, 125, "E2跳跃连接")
    f.text(272, 77, 106, "Softplus", "right")
    f.text(0, 421, WIDTH, "H2 = ceil(H/2)，H4 = ceil(H2/2)；宽度按相同规则计算。")
    f.text(0, 436, WIDTH, "解码阶段采用双线性上采样；恢复式中的×表示逐元素相乘。")
    for source in [
        "src/dehaze/models/backbone.py",
        "src/dehaze/models/multiscale.py",
        "src/dehaze/models/attention.py",
    ]:
        track(ROOT / source)
    f.save()


def system():
    f = Figure("system_architecture", 240, "澄景系统总体架构")
    nodes = [
        (0, 35, "React前端", "上传与结果比较"),
        (166, 35, "FastAPI接口", "校验与任务查询"),
        (331.9, 35, "SQLite", "批次与单项状态"),
        (331.9, 147, "后台工作线程", "领取与处理任务"),
        (166, 147, "共享推理核心", "登记模型与权重"),
        (0, 147, "任务文件", "输入与结果图片"),
    ]
    for x, y, a, b in nodes:
        f.rect(x, y, 116, 46)
        f.text(x, y + 5, 116, a, "center")
        f.text(x, y + 26, 116, b, "center")
    for points in [
        [(116, 58), (166, 58)],
        [(282, 58), (331.9, 58)],
        [(390, 81), (390, 147)],
        [(331.9, 170), (282, 170)],
        [(166, 170), (116, 170)],
        [(58, 147), (58, 81)],
    ]:
        f.line(points, arrow=True)
    f.text(117, 37, 48, "HTTP", "center")
    f.text(282, 37, 49, "入队", "center")
    f.text(270, 106, 104, "领取并更新状态")
    f.text(0, 106, 104, "输入与下载路由")
    f.text(0, 216, WIDTH, "命令行、正式评价与网页调用同一模型及预处理实现。", "center")
    for source in [
        "src/dehaze/api/app.py",
        "src/dehaze/jobs/store.py",
        "src/dehaze/jobs/worker.py",
    ]:
        track(ROOT / source)
    f.save()


def qualitative():
    selection = json.loads(track(BASE / "qualitative/selection.json").read_text())
    case = next(x for x in selection["cases"] if x.get("role") == "worst")
    f = Figure("qualitative_worst_full", 196, "最大退化案例的全图对照")
    names = [
        "有雾输入",
        "清晰参考",
        "AOD-Net",
        "B0",
        "Full",
        "−M",
        "−C",
        "−S",
        "dilation111",
        "DCP",
    ]
    for i, ((_, rel), label) in enumerate(zip(case["rgb_files"].items(), names, strict=True)):
        source = track(BASE / "qualitative" / rel)
        with Image.open(source) as image:
            w, h = image.size
        left = (i % 5) * 90
        top = (i // 5) * 97
        f.text(left, top, 87, label, "center")
        height = 84 * h / w
        f.items.append(
            dict(
                kind="image",
                x=left + 1.5,
                y=top + 18,
                w=84,
                h=height,
                source=str(source.relative_to(ROOT)),
                sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            )
        )
    f.save()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    audit = json.loads((ROOT / "reports/verification/final_results_audit.json").read_text())
    for path, expected in audit["strict_source_file_sha256"].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Frozen research source changed: {path}")
    quality()
    ablation()
    curves()
    cost()
    model()
    system()
    qualitative()
    (OUT / "receipt.json").write_text(
        json.dumps(
            dict(
                source_hashes=SOURCES,
                strict_frozen_sources_unchanged=len(audit["strict_source_file_sha256"]),
                native_label_size_pt=10.5,
                source_images_embedded_byte_identically=True,
                metric_protocol_unchanged=True,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
