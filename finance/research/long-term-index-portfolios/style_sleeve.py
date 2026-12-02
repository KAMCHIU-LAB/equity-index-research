"""Compare fixed VOO, SCHD, and SPMO allocations using frozen daily adjusted closes."""

import argparse
import json
import math
import statistics
from pathlib import Path

import backtest


HERE = Path(__file__).resolve().parent
TICKERS = ("VOO", "SCHD", "SPMO")
WINDOW_YEARS = (3, 5, 10)


def allocations():
    for percent in (0, 10, 20, 40, 60, 100):
        sleeve = percent / 100
        yield f"equal_{percent}", {"VOO": 1 - sleeve, "SCHD": sleeve / 2, "SPMO": sleeve / 2}
    for ticker in ("SCHD", "SPMO"):
        yield f"{ticker.lower()}_only", {ticker: 1.0}
        yield f"{ticker.lower()}_20", {"VOO": 0.8, ticker: 0.2}


def drawdown(dates, wealth):
    drop, peak, trough, recovery = backtest.drawdown_stats(dates, wealth)
    return {"drawdown": drop, "peak": peak, "trough": trough, "recovery": recovery}


def longest_underwater(dates, relative):
    peak = 0
    best = {"underwater_sessions": 0, "calendar_days_from_peak": 0, "peak": None,
            "first_underwater": None, "last_underwater": None, "recovery": None}
    for i, value in enumerate(relative[1:], start=1):
        if value < relative[peak] and i != len(relative) - 1:
            continue
        recovered = value >= relative[peak]
        last_underwater = i - int(recovered)
        underwater_sessions = last_underwater - peak
        if underwater_sessions > best["underwater_sessions"]:
            best = {"underwater_sessions": underwater_sessions,
                    "calendar_days_from_peak": (dates[i] - dates[peak]).days,
                    "peak": str(dates[peak]), "first_underwater": str(dates[peak + 1]),
                    "last_underwater": str(dates[last_underwater]),
                    "recovery": str(dates[i]) if recovered else None}
        if recovered:
            peak = i
    return best


def comparison(dates, values, benchmark, start, end):
    strategy_growth = values[end] / values[start]
    benchmark_growth = benchmark[end] / benchmark[start]
    growth_ratio = strategy_growth / benchmark_growth
    return {"start": str(dates[start]), "end": str(dates[end]),
            "portfolio_return": strategy_growth - 1, "voo_return": benchmark_growth - 1,
            "return_gap": strategy_growth - benchmark_growth, "relative_wealth": growth_ratio}


def tally(windows):
    ratios = [row["relative_wealth"] for row in windows]
    ties = sum(math.isclose(ratio, 1.0, rel_tol=0, abs_tol=1e-12) for ratio in ratios)
    wins = sum(ratio > 1 + 1e-12 for ratio in ratios)
    return {"wins": wins, "windows": len(windows), "ties": ties, "losses": len(windows) - wins - ties}


def measure(dates, values, benchmark):
    relative = [value / base for value, base in zip(values, benchmark)]
    active = [value / previous - base / previous_base
              for previous, value, previous_base, base in zip(values, values[1:], benchmark, benchmark[1:])]
    daily_tracking_error = statistics.stdev(active)
    result = {
        "ending_usd": values[-1],
        "cagr": (values[-1] / values[0]) ** (365.2425 / (dates[-1] - dates[0]).days) - 1,
        "absolute_max_drawdown": drawdown(dates, values),
        "daily_tracking_error": daily_tracking_error,
        "annualized_tracking_error_from_daily": daily_tracking_error * math.sqrt(252),
        "relative_max_drawdown": drawdown(dates, relative),
        "longest_relative_underwater": longest_underwater(dates, relative),
        "rolling_month_end": {},
    }
    month_ends = {12 * day.year + day.month: i for i, day in enumerate(dates)}
    for years in WINDOW_YEARS:
        months = years * 12
        windows = [comparison(dates, values, benchmark, first, month_ends[month + months])
                   for month, first in month_ends.items() if month + months in month_ends]
        result["rolling_month_end"][str(years)] = {
            **tally(windows), "worst": min(windows, key=lambda row: row["relative_wealth"]),
        }

    year_ends = {day.year: i for i, day in enumerate(dates)}
    full_years = {str(year): comparison(dates, values, benchmark, year_ends[year - 1], year_ends[year])
                  for year in range(dates[0].year + 1, dates[-1].year)}
    prior_year_end = year_ends[dates[-1].year - 1]
    result["full_calendar_years"] = {**tally(full_years.values()), "by_year": full_years}
    result["relative_wealth_periods"] = {
        "through_2025": comparison(dates, values, benchmark, 0, prior_year_end),
        "2026_ytd": comparison(dates, values, benchmark, prior_year_end, len(dates) - 1),
        "through_2026_11_30": comparison(dates, values, benchmark, 0, len(dates) - 1),
    }
    return result


def build(cache):
    for ticker in TICKERS:
        if not (cache / f"{ticker}.json").is_file():
            raise FileNotFoundError(f"Missing frozen Yahoo chart file {cache / (ticker + '.json')}")
    dates, market, assets, fingerprint = backtest.load_market(TICKERS, cache)
    benchmark, _ = backtest.portfolio_curve(dates, market, {"VOO": 1.0}, "hold")
    strategies = {}
    for name, weights in allocations():
        weights = {ticker: weight for ticker, weight in weights.items() if weight > 0}
        rule = "hold" if len(weights) == 1 else "annual"
        values, trades = backtest.portfolio_curve(dates, market, weights, rule)
        strategies[name] = {"weights": weights, "rule": rule, "rebalance_dates": trades,
                            **measure(dates, values, benchmark)}
    return {
        "start_date": str(dates[0]), "end_date": str(dates[-1]), "trading_days": len(dates),
        "initial_usd": backtest.INITIAL_VALUE, "benchmark": "VOO", "data_fingerprint": fingerprint,
        "assets": assets,
        "method": {
            "prices": "Yahoo Finance daily dividend- and split-adjusted closes. USD, pre-tax, before trading costs.",
            "rebalance": "Rebalance multi-fund allocations at the last session close of each complete calendar year. "
                         "The new weights apply to the next session return. Single funds are held throughout.",
            "rolling": "Compare same-date month-end slices of the existing strategy and VOO paths. "
                       "Each window inherits the live allocation at its first close without placing a new trade. "
                       "Rank the worst window by the ending portfolio-to-VOO growth ratio. Ratios within 1e-12 of 1 count as ties.",
            "tracking_error": "Sample standard deviation of paired daily arithmetic return differences; "
                              "annualize by multiplying by sqrt(252).",
            "relative_drawdown": "Daily portfolio wealth divided by same-day VOO wealth. "
                                 "Drawdown is measured from the previous high in that ratio. "
                                 "A relative underwater spell counts closes below the prior high and excludes the recovery close. "
                                 "An unrecovered spell ends at the study cutoff.",
        },
        "strategies": strategies,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True, help="Directory with frozen VOO, SCHD, and SPMO chart JSON")
    parser.add_argument("--output", type=Path, default=HERE / "style-sleeve-results.json")
    args = parser.parse_args()
    try:
        result = build(args.cache)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
