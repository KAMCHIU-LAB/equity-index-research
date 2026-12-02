"""Independently replay the published portfolios and the 2008 stress panel."""
import argparse
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def adjusted_prices(cache, symbol):
    chart = json.loads((cache / (symbol + ".json")).read_text())["chart"]["result"][0]
    values = chart["indicators"]["adjclose"][0]["adjclose"]
    return {datetime.fromtimestamp(t, timezone.utc).date(): v
            for t, v in zip(chart["timestamp"], values) if v is not None}


def replay(prices, dates, model):
    """Roll dollar balances with each sleeve's daily return, beginning at targets."""
    weights = model["weights"]
    positions = {ticker: 10_000 * weight for ticker, weight in weights.items()}
    history = [sum(positions.values())]
    pending = False
    for index in range(1, len(dates)):
        prior, now = dates[index - 1], dates[index]
        first_session = now.year != prior.year
        if first_session and model["rule"] == "annual":
            positions = {s: history[-1] * w for s, w in weights.items()}
        if first_session and model["rule"] == "band":
            pending = any(v / history[-1] < 0.15 or v / history[-1] > 0.35
                          for v in positions.values())
        for ticker in positions:
            positions[ticker] *= prices[ticker][now] / prices[ticker][prior]
        balance = sum(positions.values())
        history.append(balance)
        if pending:
            positions = {s: balance * w for s, w in weights.items()}
            pending = False
    return history, {s: v / history[-1] for s, v in positions.items()}


def maximum_drawdown(history):
    high, worst = history[0], 0.0
    for balance in history:
        high = max(high, balance)
        worst = min(worst, balance / high - 1)
    return worst


def equal(actual, expected, description):
    if not math.isclose(actual, expected, rel_tol=3e-10, abs_tol=2e-10):
        raise ValueError(f"{description}: got {actual}, expected {expected}")


def check(cache, result_file):
    models = json.loads((HERE / "portfolios.json").read_text())
    published = json.loads(result_file.read_text())
    prices = {s: adjusted_prices(cache, s) for s in published["assets"]}
    dates = sorted(d for d in prices["VOO"] if date(2015, 10, 12) <= d <= date(2026, 11, 30))
    if len(dates) != 2800:
        raise ValueError(f"Expected 2,800 main-period prices, got {len(dates)}")
    for model in models:
        key = model["id"]
        metrics = published["portfolios"][key]["metrics"]
        history, end_weights = replay(prices, dates, model)
        annual = (history[-1] / history[0]) ** (365.2425 / (dates[-1] - dates[0]).days) - 1
        equal(history[-1], metrics["ending_value"], key + " ending value")
        equal(annual, metrics["cagr"], key + " CAGR")
        equal(maximum_drawdown(history), metrics["max_drawdown"], key + " drawdown")
        boundaries = {d.year: i for i, d in enumerate(dates)}
        previous = 0
        for year, last in boundaries.items():
            equal(history[last] / history[previous] - 1,
                  metrics["calendar_returns"][str(year)]["return"], f"{key} {year}")
            previous = last
        for first in (date(2022, 7, 5), date(2026, 7, 10), date(2026, 8, 31)):
            reset, _ = replay(prices, dates[dates.index(first):], model)
            equal(reset[-1] / reset[0] - 1, metrics[f"since_{first:%Y_%m_%d}_return"],
                  f"{key} fresh capital {first}")
        if key in ("sv", "control_hold"):
            print(key, "final weights", {s: round(w * 100, 2) for s, w in end_weights.items()})
    print(f"Verified {len(models)} portfolios, three metrics, annual returns and three fresh starts.")
    # Exact traded tickers only. VTI supplies the US market reference here.
    # These four baskets have no rebalancing inside a fresh calendar year.
    crisis = sorted(d for d in prices["VTI"] if date(2007, 12, 31) <= d <= date(2008, 12, 31))
    if len(crisis) != 254 or crisis[0] != date(2007, 12, 31) or crisis[-1] != date(2008, 12, 31):
        raise ValueError("The 2008 panel requires 254 closes; refetch with history from 2007.")
    for model in models:
        if model["id"] in ("collins", "browne", "ferri", "swensen"):
            path, _ = replay(prices, crisis, model)
            print(f'2008 {model["id"]:10s} return {path[-1] / path[0] - 1:.2%} '
                  f'drawdown {maximum_drawdown(path):.2%}')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path, help="Yahoo chart JSON directory")
    parser.add_argument("--results", type=Path, default=HERE / "results.json")
    args = parser.parse_args()
    check(args.cache, args.results)
