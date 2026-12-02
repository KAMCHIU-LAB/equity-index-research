"""Compare U.S. equity cores with daily closing, distribution-adjusted fund data."""

import argparse
import hashlib
import json
import math
import statistics
from datetime import date
from pathlib import Path

import backtest


HERE = Path(__file__).resolve().parent
START = date(1993, 1, 1)
END = backtest.END
SYMBOLS = ("VOO", "VTI", "VXF", "SPY", "VTSMX", "VFINX")


def common_days(prices, symbols, start=None, end=END):
    first = max(min(prices[symbol]) for symbol in symbols)
    if start is not None:
        first = max(first, start)
    days = [day for day in prices["SPY"] if first <= day <= end]
    if not days or days[-1] != end:
        raise ValueError(f"{symbols}: no SPY session ending on {end}")
    for symbol in symbols:
        if any(day not in prices[symbol] for day in days):
            raise ValueError(f"{symbol}: missing data on the common SPY calendar")
    return days


def value_summary(days, values):
    growth = values[-1] / values[0]
    drawdown, peak, trough, recovery = backtest.drawdown_stats(days, values)
    latest_peak_idx = 0
    underwater_sessions = 0
    longest = {"peak": None, "through": None, "recovered": None, "calendar_days": 0}

    # The date gap runs from the previous high to first recovery or the final observation.
    for i, value in enumerate(values):
        if value >= values[latest_peak_idx]:
            if i > latest_peak_idx + 1:
                span = (days[i] - days[latest_peak_idx]).days
                if span > longest["calendar_days"]:
                    longest = {"peak": str(days[latest_peak_idx]), "through": str(days[i]),
                               "recovered": True, "calendar_days": span}
            latest_peak_idx = i
        else:
            underwater_sessions += 1
    if latest_peak_idx < len(days) - 1:
        span = (days[-1] - days[latest_peak_idx]).days
        if span > longest["calendar_days"]:
            longest = {"peak": str(days[latest_peak_idx]), "through": str(days[-1]),
                       "recovered": False, "calendar_days": span}

    return {"total_return": growth - 1, "cagr": growth ** (365.2425 / (days[-1] - days[0]).days) - 1,
            "max_drawdown": drawdown, "peak": peak, "trough": trough, "recovery": recovery,
            "underwater_sessions": underwater_sessions,
            "longest_underwater": longest}


def month_ends(days):
    return {12 * day.year + day.month: day for day in days}


def period_difference(prices, broad, baseline, first, last, years):
    a = (prices[broad][last] / prices[broad][first]) ** (1 / years) - 1
    b = (prices[baseline][last] / prices[baseline][first]) ** (1 / years) - 1
    return {"start": str(first), "end": str(last), "broad_cagr": a, "baseline_cagr": b,
            "broad_minus_baseline_cagr": a - b}


def rolling_decades(prices, days, broad, baseline):
    months = month_ends(days)
    windows = [period_difference(prices, broad, baseline, first, months[month + 120], 10)
               for month, first in months.items() if month + 120 in months]
    metric = "broad_minus_baseline_cagr"
    gaps = [window[metric] for window in windows]
    return {"windows": len(windows), "broad_leads": sum(gap > 0 for gap in gaps),
            "median_cagr_gap": statistics.median(gaps), "first": windows[0], "last": windows[-1],
            "worst": min(windows, key=lambda window: window[metric]),
            "best": max(windows, key=lambda window: window[metric])}


def monthly_returns(prices, days, symbols):
    closes = list(month_ends(days).values())
    return {symbol: [prices[symbol][last] / prices[symbol][first] - 1
                     for first, last in zip(closes, closes[1:])] for symbol in symbols}


def compare(prices, broad, baseline, start=None):
    days = common_days(prices, (broad, baseline), start)
    summaries = {}
    for symbol in (broad, baseline):
        summary = value_summary(days, [prices[symbol][day] for day in days])
        summary["ending_usd_on_10000"] = 10000 * (1 + summary["total_return"])
        summaries[symbol] = summary
    a, b = summaries[broad], summaries[baseline]
    relative = value_summary(days, [prices[broad][day] / prices[baseline][day] for day in days])
    returns = monthly_returns(prices, days, (broad, baseline))
    active = [x - y for x, y in zip(returns[broad], returns[baseline])]
    return {"start": str(days[0]), "end": str(days[-1]), "sessions": len(days),
            "broad": broad, "baseline": baseline, "funds": summaries, "relative_wealth": relative,
            "broad_minus_baseline_cagr": a["cagr"] - b["cagr"],
            "broad_minus_baseline_max_drawdown": a["max_drawdown"] - b["max_drawdown"],
            "ending_usd_gap": a["ending_usd_on_10000"] - b["ending_usd_on_10000"],
            "monthly_returns": len(active),
            "annualized_monthly_tracking_error": statistics.stdev(active) * math.sqrt(12),
            "rolling_10y": rolling_decades(prices, days, broad, baseline)}


def completion_attribution(prices, start=None, end=END):
    symbols = ("VTI", "VOO", "VXF")
    days = common_days(prices, symbols, start, end)
    returns = monthly_returns(prices, days, symbols)
    delta = [a - b for a, b in zip(returns["VTI"], returns["VOO"])]
    spread = [c - b for c, b in zip(returns["VXF"], returns["VOO"])]
    mean_spread = statistics.mean(spread)
    mean_delta = statistics.mean(delta)
    centered_spread = [x - mean_spread for x in spread]
    centered_delta = [y - mean_delta for y in delta]
    slope = math.fsum(x * y for x, y in zip(centered_spread, centered_delta)) / math.fsum(
        x * x for x in centered_spread)
    intercept = mean_delta - slope * mean_spread
    error_sq = math.fsum((y - intercept - slope * x) ** 2 for x, y in zip(spread, delta))
    closes = list(month_ends(days).values())
    return {"first_month_close": str(closes[0]), "last_month_close": str(closes[-1]),
            "months": len(delta), "completion_beta": slope,
            "r_squared": 1 - error_sq / math.fsum(y * y for y in centered_delta),
            "annualized_arithmetic_broad_gap": 12 * mean_delta,
            "annualized_arithmetic_completion_component": 12 * slope * mean_spread,
            "annualized_arithmetic_intercept": 12 * intercept,
            "completion_fund": value_summary(days, [prices["VXF"][day] for day in days])}


def build(cache):
    prices = {symbol: backtest.read_prices(symbol, cache, START, START, END) for symbol in SYMBOLS}
    if min(prices["SPY"]) != date(1993, 1, 29) or min(prices["VOO"]) != date(2010, 9, 9):
        raise ValueError("The study needs the full common history of VOO/VOO's historical comparator SPY")
    if min(prices["VTSMX"]) > min(prices["SPY"]) or min(prices["VFINX"]) > min(prices["SPY"]):
        raise ValueError("Investor shares must cover the start of SPY's history")
    if min(prices["VXF"]) > min(prices["VOO"]):
        raise ValueError("The VXF proxy must cover the full VOO/VTI comparison")

    references = {"VOO": (0.1782, 0.1478), "VTI": (0.1710, 0.1425),
                  "VXF": (0.1140, 0.1101), "VTSMX": (0.1701, 0.1412)}
    issuer_check = {}
    for symbol, (one_year, decade) in references.items():
        issuer_check[symbol] = {}
        for years, official in ((1, one_year), (10, decade)):
            growth = prices[symbol][date(2025, 12, 31)] / prices[symbol][date(2025 - years, 12, 31)]
            estimated = growth ** (1 / years) - 1
            issuer_check[symbol][str(years)] = {"vendor": estimated, "issuer": official,
                                              "difference": estimated - official}
            if abs(estimated - official) > 0.001:
                raise ValueError(f"{symbol}: exceeds the 10 basis point issuer audit tolerance ({years}y)")

    return {"end": str(END), "currency": "USD", "input": "Yahoo Finance daily adjusted close",
            "inputs": {symbol: {"first": str(min(series)), "last": str(max(series)), "rows": len(series),
                                "sha256": hashlib.sha256((cache / f"{symbol}.json").read_bytes()).hexdigest()}
                       for symbol, series in prices.items()},
            "issuer_2025_total_return_spot_check": issuer_check,
            "comparisons": {
                "etf": compare(prices, "VTI", "VOO"),
                "same_etf_window_spy_control": compare(prices, "VTI", "SPY", start=min(prices["VOO"])),
                "older_etf": compare(prices, "VTI", "SPY"),
                "older_mixed_share_classes": compare(prices, "VTSMX", "SPY"),
                "older_investor_shares": compare(prices, "VTSMX", "VFINX"),
            },
            "separate_decades_vtsmx_spy": [
                period_difference(prices, "VTSMX", "SPY", date(1996, 11, 29), date(2006, 11, 30), 10),
                period_difference(prices, "VTSMX", "SPY", date(2006, 11, 30), date(2016, 11, 30), 10),
                period_difference(prices, "VTSMX", "SPY", date(2016, 11, 30), END, 10),
            ],
            "completion_attribution": {
                "full_etf_window": completion_attribution(prices),
                "through_nov_2016": completion_attribution(prices, end=date(2016, 11, 30)),
                "dec_2016_through_nov_2026": completion_attribution(prices, start=date(2016, 11, 30)),
            }}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=HERE / "us-core-results.json")
    args = parser.parse_args()
    args.output.write_text(json.dumps(build(args.cache), indent=2, allow_nan=False) + "\n", encoding="utf-8")
