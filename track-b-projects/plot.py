"""Render all report figures from saved replay results."""

import argparse
import csv
import json
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


CASES = {
    "staggered": ("Staggered", "#14667b", "o"),
    "aligned": ("Aligned", "#b44026", "s"),
}


def load_csv(path):
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def band(ax, x, samples, label, color, marker):
    ax.plot(x, [median(group) for group in samples], color=color, label=label, marker=marker)
    ax.fill_between(x, [min(group) for group in samples], [max(group) for group in samples],
                    color=color, alpha=0.15, linewidth=0)


def save(fig, output, name):
    fig.savefig(output / name, dpi=170, facecolor="white")
    plt.close(fig)


def plot_latency(rows, config, output):
    exp = config["experiment"]
    sessions = sorted(exp["sessions"])
    panels = [("hbm", exp["phase_sweep_remote_gb_s"],
               f'HBM · {config["memory"]["hbm_gb_s"]} GB/s')]
    panels += [("remote", capacity, f"Remote · {capacity} GB/s") for capacity in exp["remote_gb_s"]]
    fig, axes = plt.subplots((len(panels) + 1) // 2, 2, figsize=(9.2, 6.8),
                             layout="constrained", squeeze=False)
    for ax, (tier, capacity, title) in zip(axes.flat, panels):
        for case, (label, color, marker) in CASES.items():
            samples = [[float(row["p99_us"]) for row in rows
                        if row["case"] == case and row["tier"] == tier
                        and int(row["remote_gb_s"]) == capacity and int(row["sessions"]) == count]
                       for count in sessions]
            band(ax, range(len(sessions)), samples, label, color, marker)
        ax.set_xticks(range(len(sessions)), sessions)
        ax.set(xlabel="Concurrent sessions", ylabel="Request p99 (µs)", title=title, yscale="log")
    for ax in list(axes.flat)[len(panels):]:
        ax.set_visible(False)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper right", ncols=2, frameon=False)
    fig.suptitle("Tail latency under matched memory demand", x=0.015, ha="left", weight="bold")
    save(fig, output, "p99_sweep.png")


def plot_queues(timeline, config, output):
    exp = config["experiment"]
    phases = ("hbm", "remote")
    fig, axes = plt.subplots(2, 1, figsize=(9.2, 5.6), sharex=True, layout="constrained")
    for ax, tier in zip(axes, phases):
        for case, (label, color, _) in CASES.items():
            points = [row for row in timeline if row["tier"] == tier and row["case"] == case]
            ax.step([float(row["time_us"]) / 1000 for row in points],
                    [int(row["waiting_requests"]) for row in points],
                    where="post", label=label, color=color, linewidth=1.35)
        ax.set(title="HBM queue" if tier == "hbm" else "Remote queue", ylabel="Waiting requests")
    axes[-1].set_xlabel(f'Time in turn {exp["timeline_round"] + 1} (ms)')
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside upper right", ncols=2, frameon=False)
    title = f'{exp["reference_sessions"]} sessions · {exp["phase_sweep_remote_gb_s"]} GB/s remote'
    fig.suptitle(title, x=0.015, ha="left", weight="bold")
    save(fig, output, "queue_timeline.png")


def plot_phase(rows, config, output):
    exp = config["experiment"]
    widths = sorted([exp["aligned_us"], *exp["intermediate_us"], exp["staggered_us"]])
    x = [width / 1000 for width in widths]
    selected = [row for row in rows if row["tier"] == "remote"
                and int(row["sessions"]) == exp["reference_sessions"]
                and int(row["remote_gb_s"]) == exp["phase_sweep_remote_gb_s"]]
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.9), layout="constrained")
    for ax, field, ylabel, color in zip(
        axes, ("p99_us", "peak_arrival_gb_s"),
        ("Remote request p99 (µs)", "Peak remote arrivals (GB/s)"), ("#b44026", "#14667b"),
    ):
        groups = [[float(row[field]) for row in selected if int(row["phase_window_us"]) == width]
                  for width in widths]
        band(ax, x, groups, None, color, "o")
        ax.set(xlabel="Session phase window (ms)", ylabel=ylabel, xscale="log")
        ax.set_xticks(x, [f"{value:g}" for value in x])
        ax.tick_params(axis="x", which="minor", bottom=False)
    fig.suptitle("Sensitivity to resume-time dispersion", x=0.015, ha="left", weight="bold")
    save(fig, output, "phase_sensitivity.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    figures = args.results / "figures"
    figures.mkdir(exist_ok=True)
    config = json.loads((args.results / "config.json").read_text(encoding="utf-8"))
    runs = load_csv(args.results / "runs.csv")
    timeline = load_csv(args.results / "queue_timeline.csv")
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.alpha": 0.2,
    })
    plot_latency(runs, config, figures)
    plot_queues(timeline, config, figures)
    plot_phase(runs, config, figures)
    print(f"Saved three figures to {figures}")


if __name__ == "__main__":
    main()
