"""Draw the verified original AOD graph with legible paper-size labels.

This is an implementation diagram, not a trained result. All concatenation
inputs follow the pinned author's Caffe graph and local AODOriginal class.
"""

import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/figures/design"
FEATURE = "#526c76"
MAIN = "#263d44"
FONT = 10


def box(ax, center, title, detail, width=2.65, height=0.88, feature=False):
    x, y = center
    ax.add_patch(
        Rectangle(
            (x - width / 2, y - height / 2),
            width,
            height,
            facecolor="#e9f0f1" if feature else "#f7f8f8",
            edgecolor=MAIN,
            linewidth=1.0,
        )
    )
    ax.text(x, y + 0.19, title, ha="center", va="center", fontsize=FONT, weight="bold")
    ax.text(x, y - 0.19, detail, ha="center", va="center", fontsize=FONT, linespacing=1.1)


def route(ax, points, color=MAIN, arrow=True, dashed=False):
    xs, ys = zip(*points, strict=True)
    ax.plot(xs, ys, color=color, linewidth=0.95, linestyle="--" if dashed else "-", zorder=1)
    if arrow:
        ax.add_patch(
            FancyArrowPatch(
                points[-2],
                points[-1],
                arrowstyle="-|>",
                mutation_scale=10,
                linewidth=0.95,
                color=color,
                linestyle="--" if dashed else "-",
                zorder=2,
            )
        )


def branch(ax, point):
    ax.plot(*point, "o", color=FEATURE, markersize=2.6, zorder=3)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none"})
    fig, ax = plt.subplots(figsize=(6, 8.5))
    fig.subplots_adjust(left=0.015, right=0.985, bottom=0.02, top=0.98)
    ax.set(xlim=(-0.08, 6.35), ylim=(-0.2, 12.6))
    ax.axis("off")
    ax.text(
        3.12,
        12.26,
        "Original AOD-Net: five-layer K estimation",
        ha="center",
        fontsize=11.5,
        weight="bold",
    )
    right, left = 4.43, 1.76
    input_y, conv1_y, conv2_y = 11.55, 10.20, 8.84
    conv3_y, conv4_y, conv5_y = 7.13, 5.42, 3.71
    restore_y, output_y = 2.18, 0.72
    box(ax, (right, input_y), "Input I", "RGB: 3 x H x W")
    for index, y, kernel, channels in [
        (1, conv1_y, 1, 3),
        (2, conv2_y, 3, 3),
        (3, conv3_y, 5, 6),
        (4, conv4_y, 7, 6),
        (5, conv5_y, 3, 12),
    ]:
        output = "K" if index == 5 else f"x{index}"
        box(
            ax,
            (right, y),
            f"conv{index} + ReLU -> {output}",
            f"{kernel} x {kernel}, {channels} -> 3 channels",
        )
    for y, label, channel_label in [
        (conv3_y, "cat(x1, x2)", "3 + 3 = 6 channels"),
        (conv4_y, "cat(x2, x3)", "3 + 3 = 6 channels"),
        (conv5_y, "cat(x1, x2, x3, x4)", "4 x 3 = 12 channels"),
    ]:
        box(ax, (left, y), label, channel_label, width=2.30, feature=True)
        route(ax, [(left + 1.15, y), (right - 1.325, y)])
    route(ax, [(right, input_y - 0.44), (right, conv1_y + 0.44)])
    route(ax, [(right, conv1_y - 0.44), (right, conv2_y + 0.44)])
    # The three left rails carry already-activated x1, x2 and x3.
    tracks = [(0.10, conv1_y, "x1"), (0.27, conv2_y, "x2")]
    for x, y, label in tracks:
        route(ax, [(right - 1.325, y), (x, y), (x, conv5_y)], color=FEATURE, arrow=False)
        ax.text(1.32, y + 0.13, label, color=MAIN, fontsize=FONT, ha="center")
    route(ax, [(0.10, conv3_y + 0.19), (left - 1.15, conv3_y + 0.19)], color=FEATURE)
    branch(ax, (0.10, conv3_y + 0.19))
    # x2 reaches concat1 from above and concat2/3 from its vertical rail.
    route(
        ax,
        [(right, conv2_y - 0.44), (right, 8.09), (2.15, 8.09), (2.15, conv3_y + 0.44)],
        color=FEATURE,
    )
    route(ax, [(0.27, conv4_y + 0.18), (left - 1.15, conv4_y + 0.18)], color=FEATURE)
    branch(ax, (0.27, conv4_y + 0.18))
    # x3 is an output of conv3; it reaches only concat2 and concat3.
    route(
        ax,
        [(right, conv3_y - 0.44), (right, 6.39), (0.44, 6.39), (0.44, conv5_y - 0.20)],
        color=FEATURE,
        arrow=False,
    )
    route(ax, [(0.44, conv4_y - 0.18), (left - 1.15, conv4_y - 0.18)], color=FEATURE)
    branch(ax, (0.44, conv4_y - 0.18))
    for x, y in [(0.10, conv5_y + 0.20), (0.27, conv5_y), (0.44, conv5_y - 0.20)]:
        route(ax, [(x, y), (left - 1.15, y)], color=FEATURE)
        branch(ax, (x, y))
    # x4 is the fourth concat3 source; no direct conv4 -> conv5 edge exists.
    route(
        ax,
        [(right, conv4_y - 0.44), (right, 4.71), (2.15, 4.71), (2.15, conv5_y + 0.44)],
        color=FEATURE,
    )
    box(ax, (right, restore_y), "Restoration", "J_pre = K * I - K + 1")
    route(ax, [(right, conv5_y - 0.44), (right, restore_y + 0.44)])
    ax.text(right + 0.13, 2.95, "K", fontsize=FONT)
    bypass = 6.06
    route(
        ax,
        [
            (right + 1.325, input_y),
            (bypass, input_y),
            (bypass, restore_y),
            (right + 1.325, restore_y),
        ],
        dashed=True,
    )
    ax.text(
        bypass - 0.12,
        6.04,
        "original I bypass",
        rotation=90,
        fontsize=FONT,
        ha="right",
        va="center",
    )
    box(ax, (right, output_y), "Final ReLU -> J", "no upper clipping")
    route(ax, [(right, restore_y - 0.44), (right, output_y + 0.44)])
    ax.text(
        1.64,
        1.85,
        "cat: channel axis\nEach conv output: 3 x H x W\nStride 1; same padding",
        fontsize=FONT,
        ha="center",
        va="center",
        linespacing=1.45,
    )
    # Fixed physical size avoids implicit tight-crop scaling at thesis insertion.
    fig.savefig(OUT / "aod_original.svg")
    fig.savefig(OUT / "aod_original.png", dpi=300)
    plt.close(fig)
    implementation = ROOT / "src/dehaze/models/aod_original.py"
    verified = json.loads((ROOT / "reports/verification/model_sources.json").read_text())["aod"]
    sources = {
        "purpose": "Original AOD implementation graph; not empirical quality evidence",
        "author_reference": verified,
        "author_source_url": "https://raw.githubusercontent.com/Boyiliee/AOD-Net/0f1d380955cce6cee44213ebef0bdb486cefff3e/test/test_template.prototxt",
        "local_implementation": str(implementation.relative_to(ROOT)),
        "local_implementation_sha256": hashlib.sha256(implementation.read_bytes()).hexdigest(),
        "command": ".venv/bin/python scripts/build_aod_figure.py",
        "geometry": {
            "source_inches": [6, 8.5],
            "minimum_source_font_pt": FONT,
            "minimum_at_15cm_width_pt": FONT * 15 / 15.24,
        },
        "formats": ["editable SVG text/shapes", "300 dpi 1800x2550 PNG"],
        "verification": {
            "concat1_to_conv3": ["x1", "x2"],
            "concat2_to_conv4": ["x2", "x3"],
            "concat3_to_conv5": ["x1", "x2", "x3", "x4"],
            "kernels": [1, 3, 5, 7, 3],
            "outputs_each_convolution": 3,
            "restore": "ReLU(K * I - K + 1)",
            "no_pono": True,
            "no_upper_clipping_before_export": True,
        },
    }
    (OUT / "aod_original_sources.json").write_text(
        json.dumps(sources, ensure_ascii=False, indent=2)
    )
    print(OUT / "aod_original.png")


if __name__ == "__main__":
    main()
