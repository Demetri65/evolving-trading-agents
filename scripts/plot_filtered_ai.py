"""Plot the filtered Sol comparison; optional dependency: matplotlib==3.10.7."""

import argparse
from pathlib import Path

from plot_policy_comparison import daily_means


def plot(baseline, parameter, ai, earlier_ai, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    series = (
        (earlier_ai, "selection_mutation", "Earlier Sol, original seeds", "#ba644d", "--", 1.4),
        (baseline, "selection_mutation", "Parameter mutation, original gate", "#c19a3a", ":", 1.5),
        (
            parameter,
            "selection_mutation",
            "Parameter mutation, same cost gate",
            "#4479aa",
            "-.",
            1.7,
        ),
        (ai, "selection_only", "Selection only, filtered seeds", "#5e6975", "--", 1.7),
        (ai, "selection_mutation", "Sol, filtered seeds + cost gate", "#087e74", "-", 2.2),
    )
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    fig, axes = plt.subplots(1, 2, figsize=(14, 6.7), sharey=True)
    for ax, rule in zip(axes, ("proportional", "uniform"), strict=True):
        curves = {path: daily_means(path, rule) for path in dict.fromkeys(s[0] for s in series)}
        dates = sorted({day for _, day in curves[ai]})
        ax.axhline(0, color="#aaaaaa", linewidth=0.9, label="Cash")
        for path, condition, label, color, style, width in series:
            values = [curves[path][condition, day] / 10000 - 1 for day in dates]
            ax.plot(dates, values, label=label, color=color, linestyle=style, linewidth=width)
        ax.set_title(f"{rule.title()} capital allocation", loc="left", fontweight="bold", pad=12)
        ax.set_xlim(dates[0], dates[-1])
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=1))
        ax.grid(axis="y", color="#e7e9ee", linewidth=0.8)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("Net return on initial simulated $10,000")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles, labels, loc="lower center", ncol=2, frameon=False, bbox_to_anchor=(0.5, 0.04)
    )
    fig.suptitle(
        "Does AI add value after reducing trading costs?",
        x=0.08,
        y=0.98,
        ha="left",
        fontsize=18,
        fontweight="bold",
    )
    fig.text(
        0.08,
        0.90,
        "2022–2024 training · three paired seeds · daily mean returns after costs",
        fontsize=10,
        color="#555555",
    )
    fig.text(
        0.08,
        0.015,
        "Paper money only. Mutation procedures differ. Forward study has not started.",
        fontsize=9,
        color="#666666",
    )
    fig.subplots_adjust(top=0.80, bottom=0.29, left=0.09, right=0.98, wspace=0.14)
    fig.savefig(output, dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("baseline", "parameter", "ai", "earlier_ai"):
        parser.add_argument(argument, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plot(args.baseline, args.parameter, args.ai, args.earlier_ai, args.output)
