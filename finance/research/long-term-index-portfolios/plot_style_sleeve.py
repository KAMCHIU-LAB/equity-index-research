"""Draw the relative wealth chart from the same frozen adjusted closes as the report."""

import argparse
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.ticker import MultipleLocator, PercentFormatter

from backtest import load_market, portfolio_curve


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("style-relative.png"))
    args = parser.parse_args()
    dates, market, _, _ = load_market(("VOO", "SCHD", "SPMO"), args.cache)
    benchmark, _ = portfolio_curve(dates, market, {"VOO": 1}, "hold")
    month_ends = [i for i, (d, nxt) in enumerate(zip(dates, dates[1:])) if d.month != nxt.month]
    sample = [0, *month_ends, len(dates) - 1]

    fig, ax = plt.subplots(figsize=(9.4, 4.0), layout="constrained")
    ax.axhline(0, color="#59656b", linewidth=0.9, linestyle="--")
    for sleeve, label, color in ((1.0, "50% SCHD / 50% SPMO", "#246380"),
                                (0.2, "80% VOO / 10% SCHD / 10% SPMO", "#a25115")):
        weights = {"VOO": 1 - sleeve, "SCHD": sleeve / 2, "SPMO": sleeve / 2}
        curve, _ = portfolio_curve(dates, market, weights, "annual")
        relative = [curve[i] / benchmark[i] - 1 for i in sample]
        ax.plot([dates[i] for i in sample], relative, color=color, label=label, linewidth=2)
        ax.scatter(dates[-1], relative[-1], s=20, color=color, zorder=3)
        ax.annotate(f"{relative[-1]:+.1%}", (dates[-1], relative[-1]), xytext=(6, 0),
                    textcoords="offset points", va="center", color=color)
    ax.set_title("Wealth relative to holding VOO", loc="left", fontweight="bold", fontsize=15)
    ax.set_ylabel("Relative wealth change")
    ax.yaxis.set_major_locator(MultipleLocator(0.04))
    ax.yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    ax.xaxis.set_major_locator(mdates.YearLocator(2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.grid(axis="y", color="#dce2e5", linewidth=0.7)
    ax.spines[["top", "right"]].set_visible(False)
    ax.margins(x=0.065)
    ax.legend(loc="upper left", frameon=False, fontsize=9)
    fig.savefig(args.output, dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    main()
