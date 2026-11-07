#!/usr/bin/env python3
"""Render actual audited split counts and data flow to verified NAS."""

import argparse
import importlib
import json
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from matplotlib.ticker import StrMethodFormatter

from dehaze.common.storage import guard_cache, verify_nas
from dehaze.data.download import sha256_file
from dehaze.data.storage import CACHE_ROOT, NAS_ROOT


def chinese_font() -> str:
    """Select the actual Simplified-Chinese TTC face; do not emit missing glyphs."""
    path = Path(
        subprocess.run(
            ["fc-match", "Noto Sans CJK SC", "-f", "%{file}"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    if path.suffix.lower() == ".ttc":
        target = CACHE_ROOT / "render_fonts/NotoSansCJKSC-Regular.otf"
        if not target.exists():
            guard_cache(32 * 1024**2)
            target.parent.mkdir(parents=True, exist_ok=True)
            ttlib = importlib.import_module("fontTools.ttLib")
            collection = ttlib.TTCollection(str(path), lazy=True)
            for face in collection.fonts:
                if face["name"].getDebugName(1) == "Noto Sans CJK SC":
                    face.save(str(target))
                    break
            else:
                raise RuntimeError("Installed collection has no Simplified-Chinese face")
            collection.close()
        path = target
    font_manager.fontManager.addfont(str(path))
    return font_manager.FontProperties(fname=str(path)).get_name()


def save_figure(figure, stem: Path):
    for extension in ("svg", "png"):
        verify_nas(stem)
        figure.savefig(stem.with_suffix("." + extension), dpi=300, facecolor="white")
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, default=Path("reports/data_validation.json"))
    parser.add_argument("--output", type=Path, default=NAS_ROOT / "outputs/data")
    args = parser.parse_args()
    guard_cache(16 * 1024**2)
    verify_nas(args.output)
    if not args.output.resolve().is_relative_to(NAS_ROOT.resolve()):
        raise ValueError("Figure output must be under this project's NAS root")
    args.output.mkdir(parents=True, exist_ok=True)
    report = json.loads(args.report.read_text())
    if not report.get("verified_real"):
        raise ValueError("Counts must come from verified real data")
    counts = report["counts"]
    plt.rcParams.update(
        {
            "font.family": chinese_font(),
            "font.size": 10,
            "svg.fonttype": "none",
            "axes.unicode_minus": False,
        }
    )
    labels = ["ITS\n训练", "ITS\n验证", "SOTS\n室内测试"]
    colors = ["#4267AD", "#55A68C", "#D59448"]
    fig, axes = plt.subplots(1, 2, figsize=(6.0, 4.1))
    for ax, field, title in zip(
        axes, ["hazy_samples", "unique_clear_images"], ["有雾样本数", "独立清晰原图数"], strict=True
    ):
        values = [counts[s][field] for s in ("train", "val", "test")]
        bars = ax.bar(labels, values, color=colors, width=0.62)
        ax.bar_label(bars, labels=[f"{v:,}" for v in values], padding=4, fontsize=10)
        ax.set_ylabel("数量（个）")
        ax.set_title(title, pad=13, fontsize=11)
        ax.set_ylim(0, max(values) * 1.23)
        ax.yaxis.set_major_formatter(StrMethodFormatter("{x:,.0f}"))
        ax.set_axisbelow(True)
        ax.yaxis.grid(alpha=0.18)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="x", labelsize=10)
    fig.subplots_adjust(left=0.14, right=0.98, top=0.88, bottom=0.28, wspace=0.48)
    fig.text(
        0.5,
        0.075,
        f"划分种子 {report['split_seed']}；按清晰原图分组。\nSOTS 500 个雾版本对应 50 张原图，房间身份未经核实。",
        ha="center",
        fontsize=9.5,
    )
    save_figure(fig, args.output / "data_counts")

    fig, ax = plt.subplots(figsize=(6.0, 4.1))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    def box(center, text, color="#E9F0F8", width=0.205, height=0.20):
        x, y = center
        ax.add_patch(
            FancyBboxPatch(
                (x - width / 2, y - height / 2),
                width,
                height,
                boxstyle="round,pad=0.008,rounding_size=0.016",
                linewidth=1,
                edgecolor="#44607A",
                facecolor=color,
            )
        )
        ax.text(x, y, text, ha="center", va="center", fontsize=9.5)

    def arrow(start, end):
        ax.add_patch(
            FancyArrowPatch(
                start, end, arrowstyle="-|>", mutation_scale=13, linewidth=1.2, color="#44607A"
            )
        )

    box((0.12, 0.72), "ITS 核查镜像\n13,990 对\n1,399 张原图")
    box((0.39, 0.72), "键配对 / 内容审计\n620×460\n异常候选 0")
    box((0.65, 0.72), "按原图分组\n种子 42\n先划分，后增强")
    box((0.89, 0.85), "训练 12,590 对\n1,259 原图组", "#E7F4EE", width=0.18, height=0.18)
    box((0.89, 0.59), "验证 1,400 对\n140 原图组", "#E7F4EE", width=0.18, height=0.18)
    arrow((0.23, 0.72), (0.277, 0.72))
    arrow((0.50, 0.72), (0.537, 0.72))
    arrow((0.762, 0.76), (0.791, 0.83))
    arrow((0.762, 0.68), (0.791, 0.61))
    box((0.12, 0.28), "SOTS-Indoor\n作者镜像\n500 个雾版本\n50 张原图", "#FCF1E3")
    box(
        (0.43, 0.28),
        "跨来源 RGB 核对\n500 有雾 / 50 清晰\n逐像素一致\n无额外裁边 / 拉伸",
        "#FCF1E3",
        width=0.27,
    )
    box((0.79, 0.28), "独立最终测试\n不参与结构与权重选择", "#FCF1E3", width=0.27)
    arrow((0.23, 0.28), (0.285, 0.28))
    arrow((0.573, 0.28), (0.645, 0.28))
    ax.text(
        0.5,
        0.015,
        "原包 / 收据保留 NAS；活动图片在 ≤40 GiB SSD 缓存。\n原图组不等同于已核实房间。",
        ha="center",
        fontsize=9.5,
        color="#465868",
    )
    fig.subplots_adjust(left=0.015, right=0.99, bottom=0.10, top=0.96)
    save_figure(fig, args.output / "data_split_flow")
    files = [
        args.output / name
        for name in (
            "data_counts.svg",
            "data_counts.png",
            "data_split_flow.svg",
            "data_split_flow.png",
        )
    ]
    receipt = {
        "source_report": str(args.report.resolve()),
        "source_report_sha256": sha256_file(args.report),
        "manifest_sha256": report["manifest_sha256"],
        "counts": counts,
        "command": ".venv/bin/python scripts/plot_data.py",
        "matplotlib_version": matplotlib.__version__,
        "source_width_inches": 6.0,
        "target_width_cm": 15,
        "minimum_source_font_pt": 9.5,
        "minimum_paper_font_pt": 9.5 * 15 / 15.24,
        "files": [{"path": str(p), "sha256": sha256_file(p)} for p in files],
    }
    verify_nas(args.output)
    (args.output / "figure_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    )
    Path("reports/data_figures.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        json.dumps(
            {"output": str(args.output), "files": [str(p) for p in files]}, ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
