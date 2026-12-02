"""Fixed-end daily ETF/fund backtests; long-history substitutions stay separate."""
import argparse
import calendar
import hashlib
import json
import math
import random
import statistics
from datetime import date, datetime
from pathlib import Path

import backtest
from verify import replay, maximum_drawdown

HERE = Path(__file__).resolve().parent
END = date(2026, 11, 30)
FIRST_DOWNLOAD = date(1993, 1, 1)
OVERLAP = date(2015, 10, 12)
# The older same-ticker HOLDRS product had different rules.
PRODUCT_FLOOR = {"SMH": date(2011, 12, 21)}
# Fixed fund substitutions, expressed in percentage points. Separate ids avoid
# mixing an ETF path with an index, a different fund or a different mandate.
SUBSTITUTES = [
    ("spy", "voo", "hold", {"SPY": 100}),
    ("us_total", "collins", "hold", {"VTSMX": 100}),
    ("short_treasury", "buffett", "annual", {"SPY": 90, "VFISX": 10}),
    ("balanced", "couch", "annual", {"SPY": 50, "VBMFX": 50}),
    ("international_tips", "margarita", "annual", {"VTI": 1, "VGTSX": 1, "TIP": 1}),
    ("core_four", "ferri", "annual", {"VTSMX": 35, "VGTSX": 15, "VGSIX": 10, "VBMFX": 40}),
    ("six_assets", "swensen", "annual", {"VTI": 30, "EFA": 15, "VWO": 5, "VNQ": 20, "IEF": 15, "TIP": 15}),
    ("small_value", "merriman", "annual", {"SPY": 50, "IJS": 50}),
    ("four_equal", "bernstein", "annual", {"SPY": 25, "NAESX": 25, "VGTSX": 25, "VFISX": 25}),
    ("technology", "sv", "hold", {"SPY": 50, "VGT": 25, "SOXX": 25}),
]
DECISION_CASES = [
    ("market", {"VOO": 100}),
    ("dividend20", {"VOO": 80, "SCHD": 20}),
    ("momentum20", {"VOO": 80, "SPMO": 20}),
    ("both20", {"VOO": 80, "SCHD": 10, "SPMO": 10}),
    ("bills20", {"VOO": 80, "BIL": 20}),
]


def model(name, rule, weights):
    total = sum(weights.values())
    return {"id": name, "rule": rule, "weights": {s: w / total for s, w in weights.items()}}


def month_ends(days):
    return list({(d.year, d.month): i for i, d in enumerate(days)}.values())


def observed_path(prices, days, item):
    for symbol in item["weights"]:
        if any(d not in prices[symbol] for d in days):
            raise ValueError(f"{symbol}: gaps in the eligible trading calendar")
    values, _ = backtest.portfolio_curve(days, prices, item["weights"], item["rule"])
    independent, _ = replay(prices, days, item)
    for d, left, right in zip(days, values, independent):
        if not math.isclose(left, right, rel_tol=1e-10):
            raise AssertionError(f"{item['id']}: independent valuation differs at {d}")
    return values


def statistics_for(days, values):
    dd, peak, trough, recovery = backtest.drawdown_stats(days, values)
    if not math.isclose(dd, maximum_drawdown(values), abs_tol=1e-12):
        raise AssertionError("Independent drawdown differs")
    cagr = (values[-1] / values[0]) ** (365.2425 / (days[-1] - days[0]).days) - 1
    return {"ending_usd": values[-1], "cagr": cagr, "max_drawdown": dd,
            "peak": peak, "trough": trough, "recovery": recovery}


def monthly_comparison(days, case, baseline):
    idx = month_ends(days)
    a = [case[j] / case[i] - 1 for i, j in zip(idx, idx[1:])]
    b = [baseline[j] / baseline[i] - 1 for i, j in zip(idx, idx[1:])]
    errors = [x - y for x, y in zip(a, b)]
    avg_a, avg_b = statistics.mean(a), statistics.mean(b)
    cov = sum((x - avg_a) * (y - avg_b) for x, y in zip(a, b)) / (len(a) - 1)
    diffs = [case[j] / case[i] - baseline[j] / baseline[i] for i, j in zip(idx, idx[12:])]
    return {"complete_months": len(a), "monthly_correlation": cov / (statistics.stdev(a) * statistics.stdev(b)),
            "annual_tracking_error": statistics.stdev(errors) * math.sqrt(12),
            "worst_rolling_12m_return_gap": min(diffs),
            "max_relative_drawdown_daily": maximum_drawdown([x / y for x, y in zip(case, baseline)])}


def relative_growth_uncertainty(days, case, benchmark):
    """Circular paired month blocks; growth is annualized relative wealth, not CAGR subtraction."""
    idx = month_ends(days)
    active = [math.log(case[j] / case[i]) - math.log(benchmark[j] / benchmark[i])
              for i, j in zip(idx, idx[1:])]
    def annualized(logs):
        return math.expm1(12 * statistics.mean(logs))
    out = {"first_close": str(days[idx[0]]), "last_close": str(days[idx[-1]]),
           "months": len(active), "annualized_relative_growth": annualized(active), "intervals": {}}
    for block in (12, 24):
        rng = random.Random(20261202 + block)
        trials = []
        for _ in range(5000):
            sample = []
            while len(sample) < len(active):
                start = rng.randrange(len(active))
                sample.extend(active[(start + offset) % len(active)] for offset in range(block))
            trials.append(annualized(sample[:len(active)]))
        trials.sort()
        out["intervals"][str(block)] = {"trials": len(trials), "p025": trials[124], "p975": trials[4874]}
    return out


def reconcile_distributions(prices, cache):
    """Reconcile dated issuer cash flows against the vendor's embedded adjustment factors."""
    payments = (
        ("VBMFX", date(2025, 8, 29), 0.0312353850, 9.70),
        ("VBMFX", END, 0.0327203810, 9.38),
        ("VFISX", END, 0.0357816540, 9.69),
    )
    records = []
    for symbol, day, dividend, nav in payments:
        chart = json.loads((cache / f"{symbol}.json").read_bytes())["chart"]["result"][0]
        closes = chart["indicators"]["quote"][0]["close"]
        raw = {datetime.fromtimestamp(t, backtest.EXCHANGE_TZ).date(): close
               for t, close in zip(chart["timestamp"], closes)}
        series = prices[symbol]
        prior = max(d for d in series if d < day)
        if not math.isclose(raw[day], nav, abs_tol=0.001):
            raise ValueError(f"{symbol}: close on {day} differs from issuer NAV")
        vendor_factor = (series[day] / series[prior]) / (raw[day] / raw[prior])
        target_factor = 1 + dividend / nav
        if math.isclose(vendor_factor, 1.0, abs_tol=0.000005):
            for d in series:
                if d >= day:
                    series[d] *= target_factor
            status = "added_on_reinvestment_date"
        elif math.isclose(vendor_factor, target_factor, abs_tol=0.00005):
            status = "already_in_vendor_return"
        else:
            raise ValueError(f"{symbol}: unexpected adjustment factor {vendor_factor} on {day}")
        records.append({"symbol": symbol, "date": str(day), "amount_per_share": dividend,
                        "reinvestment_nav": nav, "observed_adjustment_factor": vendor_factor,
                        "treatment": status, "source": f"https://investor.vanguard.com/irr/funds/profile/{symbol}.json"})
    return records


def build(cache):
    original = [p for p in backtest.read_portfolios(HERE / "portfolios.json") if p["group"] != "scenario"]
    extra = [model(i, r, w) for i, _, r, w in SUBSTITUTES]
    decision = [model(i, "annual", w) for i, w in DECISION_CASES]
    symbols = sorted({s for m in original + extra + decision for s in m["weights"]})
    prices = {s: backtest.read_prices(s, cache, FIRST_DOWNLOAD, FIRST_DOWNLOAD, END) for s in symbols}
    distribution_audit = reconcile_distributions(prices, cache)
    sessions = list(prices["SPY"])
    if sessions[0] > date(1996, 11, 29) or sessions[-1] != END:
        raise ValueError("SPY cache must cover November 1996 through November 2026")
    first = {s: max(min(series), PRODUCT_FLOOR.get(s, date.min)) for s, series in prices.items()}
    inputs = {s: {"first_usable_in_download": str(first[s]), "last": str(max(series)),
                  "sha256": hashlib.sha256((cache / f"{s}.json").read_bytes()).hexdigest()}
              for s, series in prices.items()}
    result = {"end": str(END), "initial_usd": 10000, "inputs": inputs, "distribution_reconciliation": distribution_audit, "windows": {}}
    for years in (10, 20, 30):
        month_end = date(END.year - years, END.month, calendar.monthrange(END.year - years, END.month)[1])
        start = max(d for d in sessions if d <= month_end)
        days = [d for d in sessions if start <= d <= END]
        panel = {"start": str(start), "end": str(END), "sessions": len(days)}
        for panel_name, items in (("original", original), ("substitutes", extra)):
            records = {}
            for item in items:
                unavailable = {s: str(first[s]) for s in item["weights"] if first[s] > start}
                if unavailable:
                    records[item["id"]] = {"unavailable_at_start": unavailable}
                else:
                    records[item["id"]] = statistics_for(days, observed_path(prices, days, item))
            panel[panel_name] = records
        result["windows"][str(years)] = panel

    days = [d for d in sessions if OVERLAP <= d <= END]
    originals = {m["id"]: observed_path(prices, days, m) for m in original}
    result["proxy_overlap"] = {}
    for proxy, (_, benchmark, _, _) in zip(extra, SUBSTITUTES):
        path = observed_path(prices, days, proxy)
        primary = originals[benchmark]
        result["proxy_overlap"][proxy["id"]] = {
            "original": benchmark, "weights": proxy["weights"], "rule": proxy["rule"],
            "proxy_minus_original_cagr": statistics_for(days, path)["cagr"] - statistics_for(days, primary)["cagr"],
            **monthly_comparison(days, path, primary)}
    result["paired_blocks_annual_vs_voo"] = relative_growth_uncertainty(days, originals["control_annual"], originals["voo"])
    result["decision_cases"] = {}
    for item in decision:
        path = observed_path(prices, days, item)
        result["decision_cases"][item["id"]] = {"weights": item["weights"], **statistics_for(days, path),
                                                **monthly_comparison(days, path, originals["voo"])}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True, help="Dedicated full-history Yahoo chart cache")
    parser.add_argument("--output", type=Path, default=HERE / "horizon-results.json")
    args = parser.parse_args()
    args.output.write_text(json.dumps(build(args.cache), indent=2, allow_nan=False) + "\n")
