"""Plot serving-level and shared CXL outcomes from the verified results."""

import argparse
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from analyze import read_rows


PATTERNS = {"cohort": ("Cohort start", "#b43f28", "s"),
            "staggered": ("Staggered start", "#116377", "o")}


def plot_points(ax, rows, x, group_key, metric, xlabel, ylabel, log=False):
    for pattern, (label, color, marker) in PATTERNS.items():
        groups = [[float(row[metric]) for row in rows if row["pattern"] == pattern
                   and int(row[group_key]) == value] for value in x]
        ax.plot(range(len(x)), [median(group) for group in groups],
                label=label, color=color, marker=marker)
        ax.fill_between(range(len(x)), [min(group) for group in groups],
                        [max(group) for group in groups], color=color, alpha=0.17, linewidth=0)
    ax.set_xticks(range(len(x)), x)
    ax.set(xlabel=xlabel, ylabel=ylabel)
    if log:
        ax.set_yscale("log")


def save(fig, path, title):
    fig.suptitle(title, x=0.02, ha="left", weight="bold")
    handles, labels = fig.axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper right", ncols=2, frameon=False)
    fig.savefig(path, dpi=170, facecolor="white")
    plt.close(fig)


def main(results):
    rows = read_rows(results / "summary.csv")
    sizes = sorted({int(row["sessions"]) for row in rows})
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True, "grid.alpha": 0.2,
    })
    figures = results / "figures"
    figures.mkdir(exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 4.2), layout="constrained", sharey=True)
    for ax, architecture, caption in zip(
        axes, ("hbm", "cxl64"), ("Weights in HBM", "Shared CXL at 64 GB/s"),
    ):
        selected = [row for row in rows if row["architecture"] == architecture]
        plot_points(ax, selected, sizes, "sessions", "call_p99_ms", "Sessions", "LLM call p99 (ms)",
                    log=True)
        ax.set_title(caption)
    save(fig, figures / "serving_tail.png", "Serving latency by session cohort")

    selected = [row for row in rows if int(row["sessions"]) == 64 and int(row["cxl_gb_s"]) > 0]
    bandwidths = sorted({int(row["cxl_gb_s"]) for row in selected})
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 4.2), layout="constrained")
    plot_points(axes[0], selected, bandwidths, "cxl_gb_s", "cxl_transfer_p99_ms",
                "CXL bandwidth (GB/s)", "CXL transfer p99 (ms)")
    plot_points(axes[1], selected, bandwidths, "cxl_gb_s", "cxl_busy_pct",
                "CXL bandwidth (GB/s)", "CXL device busy time (%)")
    save(fig, figures / "cxl_sensitivity.png", "Shared CXL sensitivity at 64 sessions")

    trace = read_rows(results / "queue_timeline.csv")
    fig, ax = plt.subplots(figsize=(9.8, 4.1), layout="constrained")
    for pattern, (label, color, _) in PATTERNS.items():
        points = [(float(row["time_ms"]), int(row["waiting"])) for row in trace
                  if row["pattern"] == pattern]
        ax.step([0, *[time for time, _ in points]], [0, *[count for _, count in points]],
                where="post", color=color, label=label, linewidth=1.4)
    ax.set(xlim=(0, 400), ylim=(0, None), xlabel="Simulated time (ms)",
           ylabel="Waiting transfers on shared CXL")
    save(fig, figures / "cxl_queue.png", "CXL queue during the first 400 ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    main(parser.parse_args().results)
