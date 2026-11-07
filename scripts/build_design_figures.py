"""Precise implementation diagrams; these are structure evidence, not model outputs."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports/figures/design"


def box(ax, x, y, title, detail, width=1.5, height=0.9, color="#edf1f2"):
    ax.add_patch(
        Rectangle(
            (x - width / 2, y - height / 2),
            width,
            height,
            facecolor=color,
            edgecolor="#43555b",
            linewidth=1,
        )
    )
    ax.text(x, y + 0.12, title, ha="center", va="center", fontsize=10, weight="bold")
    ax.text(x, y - 0.19, detail, ha="center", va="center", fontsize=10)


def arrow(ax, start, end, label=None, dashed=False):
    ax.add_patch(
        FancyArrowPatch(
            start,
            end,
            arrowstyle="-|>",
            mutation_scale=12,
            color="#43555b",
            linewidth=1.2,
            linestyle="--" if dashed else "-",
        )
    )
    if label:
        ax.text(
            (start[0] + end[0]) / 2,
            (start[1] + end[1]) / 2 + 0.14,
            label,
            ha="center",
            fontsize=8,
            bbox={"facecolor": "white", "edgecolor": "none", "pad": 2},
        )


def save(fig, name):
    # Keep the physical canvas: a 6-inch source inserted at 15 cm preserves
    # 9-point labels instead of shrinking a long chain to unreadable text.
    fig.savefig(OUT / f"{name}.svg")
    fig.savefig(OUT / f"{name}.png", dpi=300)
    plt.close(fig)


def model():
    fig, ax = plt.subplots(figsize=(6, 7.6))
    fig.subplots_adjust(left=0.02, right=0.98, bottom=0.02, top=0.98)
    ax.set(xlim=(-0.2, 6.2), ylim=(-0.8, 10))
    ax.axis("off")
    for x, y, title, detail in [
        (1, 8.8, "Input I", "3, H x W"),
        (1, 7, "E1", "16, H x W"),
        (1, 5, "E2", "32, H2 x W2"),
        (1, 3, "E3", "64, H4 x W4"),
        (5, 3, "D2", "32, H2 x W2"),
        (5, 5, "D1", "16, H x W"),
        (5, 7, "K head", "3, H x W"),
        (5, 8.8, "Restoration", "K * I - K + 1"),
    ]:
        box(ax, x, y, title, detail, width=1.85)
    for top, bottom in [(8.8, 7), (7, 5), (5, 3), (3, 1)]:
        arrow(ax, (1, top - 0.45), (1, bottom + 0.45))
    for bottom, top in [(1, 3), (3, 5), (5, 7), (7, 8.8)]:
        arrow(ax, (5, bottom + 0.45), (5, top - 0.45))
    ax.text(5.15, 7.9, "Softplus", ha="left", fontsize=10)
    for x, title, detail in [
        (1, "M", "d = 1, 2, 4"),
        (3, "C", "shared MLP"),
        (5, "S", "7 x 7, spatial"),
    ]:
        box(ax, x, 1, title, detail, width=1.55, color="#deefeb")
    arrow(ax, (1.775, 1), (2.225, 1))
    arrow(ax, (3.775, 1), (4.225, 1))
    for encoder_y, decoder_y, track_x, label in [(7, 5.2, 3, "E1 skip"), (5, 3.2, 2.6, "E2 skip")]:
        ax.plot(
            [1.925, track_x, track_x],
            [encoder_y, encoder_y, decoder_y],
            color="#43555b",
            linestyle="--",
            linewidth=1.1,
        )
        arrow(ax, (track_x, decoder_y), (4.075, decoder_y), dashed=True)
        ax.text(
            3.1 if encoder_y == 7 else 2.7,
            encoder_y + 0.15 if encoder_y == 7 else 4.4,
            label,
            fontsize=10,
        )
    arrow(ax, (1.925, 8.8), (4.075, 8.8), "original I")
    ax.text(3, 9.6, "K estimation backbone with M / C / S", ha="center", fontsize=11, weight="bold")
    ax.text(3, -0.05, "H2=ceil(H/2), W2=ceil(W/2)", ha="center", fontsize=10)
    ax.text(3, -0.37, "H4=ceil(H2/2), W4=ceil(W2/2)", ha="center", fontsize=10)
    ax.text(
        3, -0.69, "Decoder: bilinear resize + concatenate with each skip", ha="center", fontsize=10
    )
    save(fig, "model_backbone")


def system():
    fig, ax = plt.subplots(figsize=(6, 5))
    fig.subplots_adjust(left=0.02, right=0.98, bottom=0.02, top=0.98)
    ax.set(xlim=(-0.2, 6.2), ylim=(-0.3, 5.2))
    ax.axis("off")
    box(ax, 1, 3.8, "React client", "upload / observe", width=1.75)
    box(ax, 3, 3.8, "FastAPI", "validate / serve", width=1.75)
    box(ax, 5, 3.8, "SQLite queue", "persistent status", width=1.75)
    arrow(ax, (1.875, 3.8), (2.125, 3.8))
    ax.text(2, 4.45, "HTTP", ha="center", fontsize=10)
    arrow(ax, (3.875, 3.8), (4.125, 3.8))
    ax.text(4, 4.45, "enqueue", ha="center", fontsize=10)
    box(ax, 5, 1.6, "Single worker", "bounded tasks", width=1.75)
    box(ax, 3, 1.6, "Inference core", "registry / weights", width=1.75)
    box(ax, 1, 1.6, "Local files", "input / output", width=1.75)
    arrow(ax, (5, 3.35), (5, 2.05))
    ax.text(5.15, 2.6, "claim\nupdate", fontsize=10)
    arrow(ax, (4.125, 1.6), (3.875, 1.6))
    arrow(ax, (2.125, 1.6), (1.875, 1.6))
    ax.text(2, 0.95, "atomic PNG", ha="center", fontsize=10)
    arrow(ax, (1, 2.05), (1, 3.35))
    ax.text(1.15, 2.6, "input /\nresult routes", fontsize=10)
    ax.text(
        3, 4.9, "Persistent bounded processing service", ha="center", fontsize=11, weight="bold"
    )
    ax.text(3, 0.35, "Local SSD: code, live SQLite, current weights", ha="center", fontsize=10)
    ax.text(3, 0.0, "Verified NAS: datasets, recoverable exports", ha="center", fontsize=10)
    save(fig, "system_architecture")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none"})
    model()
    system()
    (OUT / "sources.json").write_text(
        json.dumps(
            {
                "purpose": "implementation structure diagrams, not empirical quality evidence",
                "model": [
                    "src/dehaze/models/backbone.py",
                    "src/dehaze/models/multiscale.py",
                    "src/dehaze/models/attention.py",
                ],
                "system": [
                    "src/dehaze/api/app.py",
                    "src/dehaze/jobs/store.py",
                    "src/dehaze/jobs/worker.py",
                ],
                "command": ".venv/bin/python scripts/build_design_figures.py",
                "formats": ["editable SVG text/shapes", "300 dpi PNG"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
