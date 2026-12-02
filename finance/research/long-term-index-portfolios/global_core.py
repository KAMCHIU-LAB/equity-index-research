"""Compare real global/US ETFs and official MSCI net total return indexes."""

import argparse
import hashlib
import json
import math
import statistics
from datetime import date, datetime
from pathlib import Path

import backtest


HERE = Path(__file__).resolve().parent
DEFAULT_RAW = HERE.parents[2] / "raw" / "global-core-2026-11-30"
END = date(2026, 11, 30)
ETFS = ("VT", "VTI", "VOO", "VXUS", "VEU")
INDEX_CODES = {
    "MSCI USA": "984000",
    "MSCI ACWI": "892400",
    "MSCI World ex USA": "991000",
    "MSCI ACWI ex USA": "899901",
}
INITIAL_VALUE = 10_000
DAYS_PER_YEAR = 365.2425
ETFS_START = date(2011, 1, 28)
EARLY_ETFS_START = date(2008, 6, 26)
MSCI_START = date(2000, 12, 29)


def parse_msci(code, payload):
    data = json.loads(payload)
    if (data["msci_index_code"], data["index_variant_type"],
            data["ISO_currency_symbol"]) != (code, "NETR", "USD"):
        raise ValueError(f"{code}: expected MSCI net total returns in USD")
    prices = {}
    previous = date.min
    for record in data["indexes"]["INDEX_LEVELS"]:
        day = datetime.strptime(str(record["calc_date"]), "%Y%m%d").date()
        level = record["level_eod"]
        if day <= previous or not math.isfinite(level) or level <= 0:
            raise ValueError(f"{code}: invalid or unordered level at {day}")
        prices[day] = float(level)
        previous = day
    if not prices:
        raise ValueError(f"{code}: no index levels in response")
    return prices


def load_series(identifiers, folder, parse):
    prices = {}
    manifest = {}
    for label, code in identifiers.items():
        path = folder / f"{code}.json"
        payload = path.read_bytes()
        series = prices[label] = parse(code, payload)
        manifest[label] = {"id": code, "first_date": str(min(series)), "last_date": str(max(series)),
                           "observations": len(series), "sha256": hashlib.sha256(payload).hexdigest()}
    return prices, manifest


def common_panel(prices, start, benchmark):
    dates = tuple(day for day in prices[benchmark] if start <= day <= END)
    if not dates or dates[0] != start or dates[-1] != END:
        raise ValueError(f"{benchmark}: expected exact range {start} to {END}")
    panel = {}
    for label, series in prices.items():
        if tuple(day for day in series if start <= day <= END) != dates:
            raise ValueError(f"{label}: calendar differs from {benchmark} in selected period")
        panel[label] = tuple(series[day] for day in dates)
    return dates, panel


def drawdown(dates, levels):
    depth, peak, trough, recovery = backtest.drawdown_stats(dates, levels)
    return {"drawdown": depth, "peak": peak, "trough": trough, "recovery": recovery}


def period(dates, values, base, i, j):
    years = (dates[j] - dates[i]).days / DAYS_PER_YEAR
    growth = values[j] / values[i]
    base_growth = base[j] / base[i]
    annual = growth ** (1 / years) - 1
    annual_base = base_growth ** (1 / years) - 1
    return {"start": str(dates[i]), "end": str(dates[j]), "return": growth - 1,
            "benchmark_return": base_growth - 1, "cagr": annual,
            "benchmark_cagr": annual_base, "cagr_gap": annual - annual_base,
            "relative_wealth": growth / base_growth,
            "ending_usd": INITIAL_VALUE * growth,
            "usd_gap": INITIAL_VALUE * (growth - base_growth)}


def recovery_to_parity(dates, values, base, i, j):
    opening_ratio = values[i] / base[i]
    ending_ratio = values[j] / base[j]
    if math.isclose(ending_ratio, opening_ratio, rel_tol=1e-12, abs_tol=0):
        return {"trailing": None, "recovery": str(dates[j]), "years_after_period_end": 0.0}

    trails = ending_ratio < opening_ratio
    for cursor in range(j + 1, len(dates)):
        ratio = values[cursor] / base[cursor]
        if (trails and ratio >= opening_ratio) or (not trails and ratio <= opening_ratio):
            return {"trailing": "series" if trails else "benchmark", "recovery": str(dates[cursor]),
                    "years_after_period_end": (dates[cursor] - dates[j]).days / DAYS_PER_YEAR}

    return {"trailing": "series" if trails else "benchmark", "recovery": None,
            "years_after_period_end": None}


def rolling_ten_year(dates, values, base, month_ends):
    comparisons = [period(dates, values, base, i, month_ends[month + 120])
                   for month, i in month_ends.items() if month + 120 in month_ends]
    if not comparisons:
        return None

    ratios = [row["relative_wealth"] for row in comparisons]
    ties = sum(math.isclose(ratio, 1, rel_tol=0, abs_tol=1e-12) for ratio in ratios)
    wins = sum(ratio > 1 + 1e-12 for ratio in ratios)
    return {"windows": len(comparisons), "wins": wins, "ties": ties,
            "losses": len(comparisons) - wins - ties,
            "first_end": comparisons[0]["end"], "last_end": comparisons[-1]["end"],
            "median_cagr_gap": statistics.median(r["cagr_gap"] for r in comparisons),
            "worst_cagr_gap": min(comparisons, key=lambda r: r["cagr_gap"]),
            "best_cagr_gap": max(comparisons, key=lambda r: r["cagr_gap"]),
            "latest": comparisons[-1]}


def panel_stats(prices, start, benchmark, periods, parity_periods, observations_per_year):
    dates, panel = common_panel(prices, start, benchmark)
    base = panel[benchmark]
    year_ends = {day.year: i for i, day in enumerate(dates)}
    month_ends = {day.year * 12 + day.month: i for i, day in enumerate(dates)}
    segments = {name: (year_ends[initial] if initial is not None else 0, year_ends[terminal])
                for name, (initial, terminal) in periods.items()}
    output = {}
    for label, values in panel.items():
        relative_levels = tuple(value / benchmark_value for value, benchmark_value in zip(values, base))
        active = tuple(value / prior_value - benchmark_value / prior_benchmark
                       for value, prior_value, benchmark_value, prior_benchmark in
                       zip(values[1:], values, base[1:], base))
        tracking = statistics.stdev(active)
        output[label] = {
            "full": period(dates, values, base, 0, len(dates) - 1),
            "absolute_max_drawdown": drawdown(dates, values),
            "relative_max_drawdown": drawdown(dates, relative_levels),
            "daily_active_return_stdev": tracking,
            "annualized_tracking_error_to_comparison_benchmark": tracking * math.sqrt(observations_per_year),
            "segments": {name: period(dates, values, base, *indices)
                         for name, indices in segments.items()},
            "parity_after_segment": {name: recovery_to_parity(dates, values, base, *segments[name])
                                     for name in parity_periods},
            "rolling_10y_month_end": rolling_ten_year(dates, values, base, month_ends),
        }
    return {"start": str(start), "end": str(END), "observations": len(dates),
            "benchmark": benchmark, "tracking_annualization_observations": observations_per_year,
            "series": output}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW,
                        help="Raw download directory containing yahoo/ and msci/.")
    parser.add_argument("--output", type=Path, default=HERE / "global-core-results.json")
    args = parser.parse_args()

    etfs, etf_manifest = load_series(
        dict(zip(ETFS, ETFS)), args.raw / "yahoo",
        lambda symbol, data: backtest.parse_prices(symbol, data, date(1993, 1, 1), END))
    indexes, msci_manifest = load_series(INDEX_CODES, args.raw / "msci", parse_msci)
    common_periods = {"2020–2024": (2019, 2024), "2022": (2021, 2022),
                      "2025": (2024, 2025), "2026 YTD": (2025, 2026)}
    index_periods = {"2001–2010": (2000, 2010), "2011–2020": (2010, 2020),
                     "2008": (2007, 2008), **common_periods}
    result = {
        "cutoff": str(END),
        "base_currency": "USD",
        "initial_value": INITIAL_VALUE,
        "sources": {"yahoo_daily_adjusted_market_close": etf_manifest,
                    "msci_daily_net_total_return_levels": msci_manifest},
        "etf_all": panel_stats(
            etfs, ETFS_START, "VTI", {"2011 first close–2019": (None, 2019), **common_periods}, (), 252),
        "etf_early": panel_stats(
            {label: etfs[label] for label in ("VT", "VTI", "VEU")},
            EARLY_ETFS_START, "VTI", {"2008 from VT first close": (None, 2008),
                                    "2009–2010": (2008, 2010), **common_periods}, (), 252),
        "msci": panel_stats(indexes, MSCI_START, "MSCI USA", index_periods,
                            ("2001–2010", "2011–2020"), 260),
    }
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
