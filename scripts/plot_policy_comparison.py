"""Render training equity curves; optional dependency: matplotlib==3.10.7."""

import argparse
import csv
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean


def daily_means(run, rule):
    if json.loads((run / "manifest.json").read_text())["status"] != "complete":
        raise ValueError("Plot only completed runs.")
    daily = {}
    with (run / "equity.csv").open() as stream:
        for row in csv.DictReader(stream):
            allocation, seed, condition = row["arm"].split("/")
            if allocation != rule:
                continue
            day = datetime.fromtimestamp(int(row["timestamp"]), UTC).date()
            daily[day, seed, condition] = float(row["equity_usd"])
    grouped = defaultdict(list)
    for (day, _, condition), balance in daily.items():
        grouped[condition, day].append(balance)
    return {key: mean(values) for key, values in grouped.items()}


def plot(old, new, output, rule):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter

    curves = (daily_means(old, rule), daily_means(new, rule))
    dates = sorted({day for _, day in curves[0]})
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=True, sharey=True)
    conditions = ("fixed_agents", "fixed_mixture", "selection_only", "selection_mutation")
    labels = ("Fixed agents", "Fixed mixture", "Selection only", "Selection + parameter mutation")
    for ax, condition, title in zip(axes.flat, conditions, labels, strict=True):
        ax.axhline(10000, color="#888888", linestyle=":", label="Cash / starting balance")
        for curve, label, color in zip(
            curves,
            ("Original signals", "Cost-filtered signals"),
            ("#bb633e", "#147d77"),
            strict=True,
        ):
            ax.plot(dates, [curve[condition, d] for d in dates], label=label, color=color, lw=1.8)
        ax.set_title(title, loc="left", fontweight="bold", pad=9)
        ax.grid(axis="y", color="#e7e9ee", lw=0.7)
        ax.set_axisbelow(True)
        ax.set_xlim(dates[0], dates[-1])
        ax.set_ylim(bottom=0)
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"${value:,.0f}"))
    for ax in axes[:, 0]:
        ax.set_ylabel("Simulated balance")
    handles, legends = axes[0, 0].get_legend_handles_labels()
    fig.legend(
        handles, legends, loc="lower center", ncol=3, frameon=False, bbox_to_anchor=(0.5, 0.04)
    )
    fig.suptitle(
        "Do stronger trade signals reduce the losses?",
        x=0.08,
        y=0.98,
        ha="left",
        fontsize=18,
        fontweight="bold",
    )
    fig.text(
        0.08,
        0.92,
        f"2022–2024 training · {rule} allocation · three paired seeds · after trading costs",
        color="#555555",
    )
    fig.text(
        0.08,
        0.015,
        "Paper money only. Same dates, costs and caps. Forward evaluation has not started.",
        fontsize=9,
        color="#555555",
    )
    fig.subplots_adjust(top=0.84, bottom=0.15, left=0.09, right=0.97, hspace=0.30, wspace=0.14)
    fig.savefig(output, dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rule", choices=("proportional", "uniform"), default="proportional")
    args = parser.parse_args()
    plot(args.old, args.new, args.output, args.rule)
