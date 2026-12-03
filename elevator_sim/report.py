"""Matplotlib charts for the report (proposal 4.1 'automatic charts of results')."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # draw to files, no window needed
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .config import PROFILE_NAMES, STRATEGY_NAMES  # noqa: E402

# Fixed colour per strategy (validated for colour-blind readers).
COLORS = {"fcfs": "#257de0", "nearest": "#f47230", "scan": "#00b894"}
CAR_COLORS = ["#257de0", "#f47230", "#00b894", "#6a4ce2", "#ec4647", "#008a17"]
TEXT = "#191919"
MUTED = "#666666"
GRID = "#e6e6e6"

PANELS = [
    ("avg_wait", "Average waiting time (s)"),
    ("max_wait", "Maximum waiting time (s)"),
    ("avg_journey", "Average journey time (s)"),
    ("distance", "Distance travelled (floors)"),
    ("utilisation", "Car utilisation (%)"),
    ("left_behind", "People left behind - car full"),
]


def _style(ax, title):
    ax.set_title(title, fontsize=10, color=TEXT, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color("#bbbbbb")
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def comparison_chart(summary: pd.DataFrame, cars: int, rate: float, path: Path) -> Path:
    frame = summary[(summary.cars == cars) & (summary.arrival_rate == rate)]
    profiles = [p for p in PROFILE_NAMES if p in set(frame.profile)]
    strategies = [s for s in STRATEGY_NAMES if s in set(frame.strategy)]
    x = np.arange(len(profiles))
    width = 0.8 / len(strategies)

    fig, axes = plt.subplots(2, 3, figsize=(15, 8.2))
    for ax, (metric, title) in zip(axes.flat, PANELS):
        for i, strategy in enumerate(strategies):
            rows = frame[frame.strategy == strategy].set_index("profile").loc[profiles]
            means = rows[f"{metric}_mean"].to_numpy()
            stds = rows[f"{metric}_std"].fillna(0).to_numpy()
            pos = x + (i - (len(strategies) - 1) / 2) * width
            ax.bar(pos, means, width * 0.92, color=COLORS[strategy],
                   label=STRATEGY_NAMES[strategy], zorder=2)
            lower = np.minimum(stds, means)          # whiskers never go below zero
            ax.errorbar(pos, means, yerr=[lower, stds], fmt="none", ecolor="#555555",
                        elinewidth=1, capsize=2.5, zorder=3)
            for xp, m, sd in zip(pos, means, stds):
                ax.annotate(f"{m:.0f}" if m >= 10 else f"{m:.1f}", (xp, m + sd),
                            xytext=(0, 2), textcoords="offset points",
                            ha="center", va="bottom", fontsize=7, color=TEXT, zorder=4)
        ax.margins(y=0.12)
        ax.set_xticks(x, [PROFILE_NAMES[p] for p in profiles])
        _style(ax, title)
    handles, labels = axes.flat[0].get_legend_handles_labels()
    runs = int(frame["runs"].iloc[0])
    fig.suptitle(f"Strategy comparison - {cars} car(s), {rate:g} passengers/min, "
                 f"mean of {runs} seeded runs (bars) with standard deviation (whiskers)",
                 fontsize=12, color=TEXT, x=0.01, ha="left")
    fig.legend(handles, labels, loc="upper right", ncol=len(strategies), frameon=False,
               fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def wait_distribution_chart(waits: pd.DataFrame, cars: int, rate: float, path: Path) -> Path:
    frame = waits[(waits.cars == cars) & (waits.arrival_rate == rate)]
    profiles = [p for p in PROFILE_NAMES if p in set(frame.profile)]
    strategies = [s for s in STRATEGY_NAMES if s in set(frame.strategy)]
    fig, axes = plt.subplots(1, len(profiles), figsize=(15, 4.6), sharey=True)
    for ax, profile in zip(np.atleast_1d(axes), profiles):
        data = [frame[(frame.profile == profile) & (frame.strategy == s)]["wait"].to_numpy()
                for s in strategies]
        box = ax.boxplot(data, patch_artist=True, widths=0.55, showfliers=True,
                         medianprops={"color": TEXT, "linewidth": 1.5},
                         flierprops={"markersize": 3, "markerfacecolor": "#999999",
                                     "markeredgecolor": "none"})
        for patch, s in zip(box["boxes"], strategies):
            patch.set_facecolor(COLORS[s])
            patch.set_edgecolor("white")
        ax.set_xticks(range(1, len(strategies) + 1), [STRATEGY_NAMES[s] for s in strategies])
        _style(ax, PROFILE_NAMES[profile])
    np.atleast_1d(axes)[0].set_ylabel("Waiting time per passenger (s)", color=MUTED)
    fig.suptitle(f"Spread of waiting times - {cars} car(s), {rate:g} passengers/min "
                 "(one run, same passengers for every strategy)",
                 fontsize=12, color=TEXT, x=0.01, ha="left")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def movement_chart(trace, floors: int, path: Path, title: str = "Elevator movement over time",
                   car_names=None) -> Path:
    """Floor of every car against time - like the appendix figure of the proposal."""
    times = np.array([t for t, _ in trace])
    positions = np.array([p for _, p in trace])
    fig, ax = plt.subplots(figsize=(11, 4.8))
    for i in range(positions.shape[1]):
        name = car_names[i] if car_names else chr(ord("A") + i)
        ax.plot(times, positions[:, i], color=CAR_COLORS[i % len(CAR_COLORS)],
                linewidth=2, label=f"Car {name}")
    ax.set_xlabel("Time (s)", color=MUTED)
    ax.set_ylabel("Floor", color=MUTED)
    ax.set_yticks(range(floors))
    ax.set_ylim(-0.3, floors - 0.7)
    ax.set_xlim(times.min(), times.max())
    _style(ax, title)
    if positions.shape[1] > 1:
        ax.legend(frameon=False, fontsize=9, loc="lower right", ncol=positions.shape[1],
                  bbox_to_anchor=(1.0, 1.0))
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return path


def make_all_charts(summary, waits, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for (cars, rate), _ in summary.groupby(["cars", "arrival_rate"]):
        tag = f"{cars}_car{'s' if cars > 1 else ''}"
        paths.append(comparison_chart(summary, cars, rate, out_dir / f"comparison_{tag}.png"))
        if not waits.empty:
            paths.append(wait_distribution_chart(waits, cars, rate,
                                                 out_dir / f"wait_spread_{tag}.png"))
    return paths
