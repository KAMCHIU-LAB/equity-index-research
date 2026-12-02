"""Reproduce the ETF comparisons using Yahoo daily adjusted closing prices."""

import argparse
import hashlib
import json
import math
import re
import statistics
import subprocess
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo


HERE = Path(__file__).resolve().parent
DOWNLOAD_START = date(2005, 1, 1)
START = date(2015, 10, 12)
END = date(2026, 11, 30)
EXPECTED_SESSIONS = 2800
INITIAL_VALUE = 10_000.0
BENCHMARK = "VOO"
EXCHANGE_TZ = ZoneInfo("America/New_York")
FRESH_STARTS = (date(2022, 7, 5), date(2026, 7, 10), date(2026, 8, 31))


def read_portfolios(path):
    portfolios = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(portfolios, list) or not portfolios:
        raise ValueError("Portfolio configuration must be a nonempty list.")
    ids = set()
    for portfolio in portfolios:
        identifier = portfolio["id"]
        if not isinstance(identifier, str) or not identifier or identifier in ids:
            raise ValueError(f"Portfolio IDs must be nonempty and unique: {identifier!r}")
        ids.add(identifier)
        rule = portfolio["rule"]
        if rule not in ("hold", "annual", "band"):
            raise ValueError(f"{identifier}: invalid rebalancing rule {rule!r}")
        weights = portfolio["weights"]
        if not isinstance(weights, dict) or not weights:
            raise ValueError(f"{identifier}: expected a nonempty ticker-to-weight mapping")
        for symbol, weight in weights.items():
            if not re.fullmatch(r"[A-Z][A-Z0-9.-]*", symbol):
                raise ValueError(f"{identifier}: invalid ticker {symbol!r}")
            if type(weight) not in (int, float) or not 0 <= weight <= 1:
                raise ValueError(f"{identifier}: invalid {symbol} weight {weight!r}")
        if not math.isclose(math.fsum(weights.values()), 1, rel_tol=0, abs_tol=1e-12):
            raise ValueError(f"{identifier}: weights must add up to 1")
        if rule == "band" and (len(weights) != 4 or any(w != 0.25 for w in weights.values())):
            raise ValueError(f"{identifier}: the Browne band rule requires four 25% allocations")
    return portfolios


def exchange_timestamp(day):
    return int(datetime.combine(day, datetime.min.time(), EXCHANGE_TZ).timestamp())


def fetch_prices(symbol, download_start=DOWNLOAD_START, start=START, end=END):
    query = urlencode({
        "period1": exchange_timestamp(download_start),
        "period2": exchange_timestamp(end + timedelta(days=1)),
        "interval": "1d",
        "events": "div,splits,capitalGains",
        "includeAdjustedClose": "true",
    })
    errors = []
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        url = f"https://{host}/v8/finance/chart/{symbol}?{query}"
        try:
            response = subprocess.run(
                ["curl", "--fail", "--silent", "--show-error", "--location",
                 "--connect-timeout", "10", "--max-time", "30", "--user-agent", "Mozilla/5.0", url],
                capture_output=True,
                check=False,
            )
            if response.returncode:
                raise ValueError(response.stderr.decode(errors="replace").strip())
            return response.stdout, parse_prices(symbol, response.stdout, start, end)
        except (OSError, ValueError) as error:
            errors.append(f"{host}: {error}")
    raise ValueError(f"{symbol}: Yahoo download failed ({'; '.join(errors)})")


def parse_prices(symbol, payload, start=START, end=END):
    try:
        result = json.loads(payload)["chart"]["result"][0]
        if result["meta"]["symbol"] != symbol:
            raise ValueError("response ticker differs from request")
        if result["meta"]["dataGranularity"] != "1d":
            raise ValueError("expected daily prices")
        timestamps = result["timestamp"]
        adjusted = result["indicators"]["adjclose"][0]["adjclose"]
    except (IndexError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{symbol}: invalid Yahoo chart response ({error})") from error

    if len(timestamps) != len(adjusted):
        raise ValueError(f"{symbol}: different timestamp and price counts")
    prices = {}
    prior_day = None
    for timestamp, price in zip(timestamps, adjusted):
        day = datetime.fromtimestamp(timestamp, EXCHANGE_TZ).date()
        if prior_day is not None and day <= prior_day:
            raise ValueError(f"{symbol}: duplicate or out-of-order exchange date {day}")
        prior_day = day
        if start <= day <= end:
            if type(price) not in (int, float) or not math.isfinite(price) or price <= 0:
                raise ValueError(f"{symbol}: missing or invalid adjusted close on {day}")
            prices[day] = float(price)
    if not prices:
        raise ValueError(f"{symbol}: no adjusted closes in the study period")
    return prices


def read_prices(symbol, cache, download_start=DOWNLOAD_START, start=START, end=END):
    if cache is None:
        _, prices = fetch_prices(symbol, download_start, start, end)
        return prices

    path = cache / f"{symbol}.json"
    if path.is_file():
        return parse_prices(symbol, path.read_bytes(), start, end)

    payload, prices = fetch_prices(symbol, download_start, start, end)
    cache.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(dir=cache, prefix=f".{symbol}.", delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(payload)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return prices


def date_fingerprint(dates, asset_hashes):
    digest = hashlib.sha256()
    for day in dates:
        digest.update(f"{day}\n".encode("ascii"))
    for symbol, asset_hash in sorted(asset_hashes.items()):
        digest.update(f"{symbol}:{asset_hash}\n".encode("ascii"))
    return digest.hexdigest()


def load_market(symbols, cache):
    market = {symbol: read_prices(symbol, cache) for symbol in sorted(symbols)}
    dates = tuple(market[BENCHMARK])
    if dates[0] != START or dates[-1] != END or len(dates) != EXPECTED_SESSIONS:
        raise ValueError(
            f"{BENCHMARK}: expected {EXPECTED_SESSIONS} sessions from {START} to {END}, "
            f"found {len(dates)} from {dates[0]} to {dates[-1]}"
        )
    sessions = set(dates)
    assets = {}
    for symbol, series in market.items():
        if tuple(series) != dates:
            missing = sorted(sessions - series.keys())
            extra = sorted(series.keys() - sessions)
            raise ValueError(f"{symbol}: dates differ from {BENCHMARK} "
                             f"(missing {len(missing)}: {missing[:4]}, extra {len(extra)}: {extra[:4]})")
        payload = "".join(f"{day},{price.hex()}\n" for day, price in series.items())
        assets[symbol] = {
            "start_date": str(dates[0]),
            "end_date": str(dates[-1]),
            "trading_days": len(dates),
            "sha256": hashlib.sha256(payload.encode("ascii")).hexdigest(),
        }
    fingerprint = date_fingerprint(dates, {symbol: asset["sha256"] for symbol, asset in assets.items()})
    return dates, market, assets, fingerprint


def portfolio_curve(dates, market, weights, rule):
    """Value the outstanding positions at each close before placing any orders."""
    symbols = tuple(sorted(weights))
    target = tuple(weights[symbol] for symbol in symbols)
    shares = tuple(INITIAL_VALUE * weight / market[symbol][dates[0]]
                   for symbol, weight in zip(symbols, target))
    year_ends = {day for day, next_day in zip(dates, dates[1:]) if day.year != next_day.year}
    values = []
    trades = []
    scheduled = False
    for day in dates:
        quote = tuple(market[symbol][day] for symbol in symbols)
        positions = tuple(count * price for count, price in zip(shares, quote))
        value = math.fsum(positions)
        values.append(value)
        if scheduled or (rule == "annual" and day in year_ends):
            shares = tuple(value * w / p for w, p in zip(target, quote))
            trades.append(str(day))
        scheduled = False
        if rule == "band" and day in year_ends:
            # A year-end breach can first change exposures at the next close.
            scheduled = any(position / value < 0.15 or position / value > 0.35
                            for position in positions)
    return values, trades


def drawdown_stats(dates, values):
    peak = 0
    worst = 0.0
    worst_peak = trough = None
    for i, value in enumerate(values):
        if value > values[peak]:
            peak = i
        drop = value / values[peak] - 1
        if drop < worst:
            worst, worst_peak, trough = drop, peak, i
    if trough is None:
        return worst, None, None, None
    recovery = next((str(dates[i]) for i in range(trough + 1, len(dates))
                     if values[i] >= values[worst_peak]), None)
    return worst, str(dates[worst_peak]), str(dates[trough]), recovery


def period_returns(dates, values, benchmark):
    year_end = {day.year: i for i, day in enumerate(dates)}
    yearly = {}
    prev_end = 0
    for year, end in year_end.items():
        yearly[str(year)] = {
            "return": values[end] / values[prev_end] - 1,
            "partial": year in (START.year, END.year),
        }
        prev_end = end
    ten_year = (values[year_end[2025]] / values[year_end[2015]]) ** (1 / 10) - 1

    month_end = {12 * day.year + day.month: i for i, day in enumerate(dates)}
    windows = [(i, month_end[month + 60])
               for month, i in month_end.items() if month + 60 in month_end]
    wins = sum((values[j] / values[i]) > (benchmark[j] / benchmark[i])
               and not math.isclose(values[j] / values[i], benchmark[j] / benchmark[i],
                                    rel_tol=1e-12, abs_tol=0)
               for i, j in windows)
    rolling = {"wins": wins, "windows": len(windows), "win_rate": wins / len(windows)}
    return ten_year, yearly, rolling


def measure(dates, values, benchmark, trades):
    years = (dates[-1] - dates[0]).days / 365.2425
    returns = [value / prior - 1 for prior, value in zip(values, values[1:])]
    daily_volatility = statistics.stdev(returns)
    drawdown, peak, trough, recovery = drawdown_stats(dates, values)
    ten_year, annual_returns, rolling = period_returns(dates, values, benchmark)
    return {
        "ending_value": values[-1],
        "cagr": (values[-1] / values[0]) ** (1 / years) - 1,
        "max_drawdown": drawdown,
        "drawdown_peak": peak,
        "drawdown_trough": trough,
        "drawdown_recovery": recovery,
        "daily_volatility": daily_volatility,
        "annualized_volatility": daily_volatility * math.sqrt(252),
        "calendar_2016_2025_cagr": ten_year,
        "calendar_returns": annual_returns,
        "rolling_60m": rolling,
        "rebalance_dates": trades,
    }


def build_results(config, cache):
    portfolios = read_portfolios(config)
    symbols = {BENCHMARK}
    for portfolio in portfolios:
        symbols.update(symbol for symbol, weight in portfolio["weights"].items() if weight)
    dates, market, assets, fingerprint = load_market(symbols, cache)
    benchmark = [market[BENCHMARK][day] for day in dates]
    output = {}
    for portfolio in portfolios:
        weights = {symbol: weight for symbol, weight in portfolio["weights"].items() if weight}
        rule = portfolio["rule"]
        values, trades = portfolio_curve(dates, market, weights, rule)
        metrics = measure(dates, values, benchmark, trades)
        for day in FRESH_STARTS:
            fresh_values, _ = portfolio_curve(dates[dates.index(day):], market, weights, rule)
            metrics[f"since_{day:%Y_%m_%d}_return"] = fresh_values[-1] / fresh_values[0] - 1
        output[portfolio["id"]] = {
            **{key: portfolio[key] for key in ("name", "group", "rule", "weights")},
            "metrics": metrics,
        }
    return {
        "start_date": str(dates[0]),
        "end_date": str(dates[-1]),
        "trading_days": len(dates),
        "initial_value": INITIAL_VALUE,
        "data_fingerprint": fingerprint,
        "assets": assets,
        "portfolios": output,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path,
                        help="Read ticker JSON files here. Missing files are downloaded via curl and saved here.")
    parser.add_argument("--output", type=Path, default=HERE / "results.json",
                        help="Output path (defaults to results.json next to this script).")
    args = parser.parse_args()
    try:
        result = build_results(HERE / "portfolios.json", args.cache)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                               encoding="utf-8")
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    main()
