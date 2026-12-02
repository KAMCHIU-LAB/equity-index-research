#!/usr/bin/env python3
"""Compare academic long-only US stock portfolios and frozen ETF adjusted closes.

The CLI requires the original French ZIPs (or their extracted CSV files) and
Yahoo chart JSON or date/adj_close CSV files. No third-party packages required.
"""

import argparse
import calendar
import csv
import hashlib
import io
import json
import math
import re
import statistics
import subprocess
import tempfile
import zipfile
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo


FRENCH = 'https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/'
FACTORS = {
    'big_high_dividend': (
        '6_Portfolios_ME_DP_2x3', 'BIG HiDP', 'six_portfolios_me_dp.html'
    ),
    'big_high_momentum': (
        '6_Portfolios_ME_Prior_12_2', 'BIG HiPRIOR', 'det_6_port_form_sz_pr_12_2.html'
    ),
}
PERIOD_YEARS = (10, 20, 30)
DEFAULT_CAP = '2026-11'
CALIBRATION_START = '2015-10'
DECADE_BOUNDARIES = ('1996-09', '2006-09', '2016-09', '2026-09')
STRESS_WINDOWS = {
    '2000-2002': ('1999-12', '2002-12'),
    '2000': ('1999-12', '2000-12'),
    '2001': ('2000-12', '2001-12'),
    '2002': ('2001-12', '2002-12'),
    '2008': ('2007-12', '2008-12'),
    '2022': ('2021-12', '2022-12'),
}
MISSING_FRENCH_VALUES = {-99.99, -999.0}


def month_key(value):
    year, month = int(value[:4]), int(value[-2:])
    if not 1 <= month <= 12:
        raise ValueError(f'Invalid month: {value}')
    return 12 * year + month - 1


def month_label(month):
    year, month_of_year = divmod(month, 12)
    return f'{year:04d}-{month_of_year + 1:02d}'


def source_record(path):
    return {'filename': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def download_zip(url, destination, proxy):
    options = ['curl', '-fsSL', '--retry', '2', '--max-time', '25']
    if proxy:
        options.extend(['--proxy', proxy])
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
        temporary_name = Path(temporary.name)
    try:
        subprocess.run([*options, url, '-o', str(temporary_name)], check=True)
        with zipfile.ZipFile(temporary_name) as archive:
            if archive.testzip() is not None:
                raise ValueError(f'Damaged archive: {url}')
        temporary_name.replace(destination)
    finally:
        temporary_name.unlink(missing_ok=True)


def read_french_monthly(path, target_column):
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as archive:
            members = [name for name in archive.namelist() if name.lower().endswith('.csv')]
            if len(members) != 1:
                raise ValueError(f'{path}: expected a single CSV in the ZIP')
            data = archive.read(members[0])
    else:
        data = path.read_bytes()
    contents = data.decode('utf-8-sig', errors='replace')
    start = re.search(
        r'^\s*(?:Value Weight Average Returns|Average Value Weighted Returns)\s*--\s*Monthly\b',
        contents,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    if start is None:
        raise ValueError(f'{path}: value-weighted monthly table not found')
    table = csv.reader(io.StringIO(contents[start.end():].lstrip()))
    columns = [column.strip() for column in next(table)]
    column = columns.index(target_column)
    returns = {}
    sentinels = []
    for row in table:
        if not row or not re.fullmatch(r'\d{6}', row[0].strip()):
            break
        month = month_key(row[0].strip())
        value = float(row[column].strip())
        if value in MISSING_FRENCH_VALUES:
            sentinels.append(month_label(month))
            continue
        if month in returns or not math.isfinite(value) or value <= -100:
            raise ValueError(f'{path}: duplicate month or invalid return in {row}')
        returns[month] = value / 100
    if not returns or sentinels:
        raise ValueError(f'{path}: no monthly returns or missing sentinels: {sentinels}')
    vintage_match = re.search(r'\b(\d{6})\s+CRSP database\b', contents)
    vintage = month_label(month_key(vintage_match[1])) if vintage_match else None
    return returns, {'raw_table_column': target_column, 'crsp_vintage': vintage,
                     'last_month': month_label(max(returns)), 'sentinels_found': sentinels}


def factor_inputs(directory, should_download, proxy):
    factors, sources = {}, {}
    for name, (stem, column, methodology) in FACTORS.items():
        zip_name = f'{stem}_CSV.zip'
        url = f'{FRENCH}ftp/{zip_name}'
        candidates = [directory / filename for filename in (zip_name, f'{stem}.csv', f'{stem}_CSV.csv')]
        path = next((candidate for candidate in candidates if candidate.is_file()), None)
        if path is None:
            if not should_download:
                raise FileNotFoundError(f'{candidates[0]}; use --download to fetch it')
            path = candidates[0]
            download_zip(url, path, proxy)
        factors[name], details = read_french_monthly(path, column)
        sources[name] = {**source_record(path), **details, 'download_url': url,
                         'methodology_url': f'{FRENCH}Data_Library/{methodology}'}
    return factors, sources


def read_adjusted_closes(path, ticker):
    if path.suffix.lower() == '.csv':
        with path.open(encoding='utf-8-sig', newline='') as file:
            return [(date.fromisoformat(row['date']), float(row['adj_close']))
                    for row in csv.DictReader(file) if row['adj_close']]
    if path.suffix.lower() != '.json':
        raise ValueError(f'{path}: adjusted-close input must be chart JSON or CSV')
    chart = json.loads(path.read_text())['chart']['result'][0]
    meta = chart['meta']
    if meta['symbol'] != ticker or meta['dataGranularity'] != '1d':
        raise ValueError(f'{path}: expected 1d Yahoo adjusted closes for {ticker}')
    exchange_zone = ZoneInfo(meta['exchangeTimezoneName'])
    adjusted_closes = chart['indicators']['adjclose'][0]['adjclose']
    if len(chart['timestamp']) != len(adjusted_closes):
        raise ValueError(f'{path}: timestamps and adjusted closes have different lengths')
    return [
        (datetime.fromtimestamp(timestamp, exchange_zone).date(), value)
        for timestamp, value in zip(chart['timestamp'], adjusted_closes)
        if value is not None
    ]


def month_end_closes(path, ticker):
    last_by_month = {}
    for session, close in sorted(read_adjusted_closes(path, ticker)):
        if not math.isfinite(close) or close <= 0:
            raise ValueError(f'{path}: invalid adjusted close on {session.isoformat()}')
        month = 12 * session.year + session.month - 1
        if month in last_by_month and last_by_month[month][0] == session:
            raise ValueError(f'{path}: duplicate adjusted close on {session.isoformat()}')
        last_by_month[month] = (session, close)
    if not last_by_month:
        raise ValueError(f'{path}: no adjusted closes')
    # Month-end input must reach the last trading week. This also excludes a
    # current partial month without relying on the host's timezone or date.
    return {
        m: (session, value) for m, (session, value) in last_by_month.items()
        if calendar.monthrange(session.year, session.month)[1] - session.day <= 3
    }


def cached_price(directory, ticker):
    candidates = (directory / f'{ticker}.json', directory / f'{ticker}.csv')
    path = next((candidate for candidate in candidates if candidate.is_file()), None)
    if path is None:
        raise FileNotFoundError(f'Expected {candidates[0]} or {candidates[1]}')
    return path


def price_returns(closes, start, end):
    missing = [month_label(m) for m in range(start, end + 1) if m not in closes]
    if missing:
        raise ValueError(f'Missing month-end price(s): {", ".join(missing)}')
    return [closes[m][1] / closes[m - 1][1] - 1 for m in range(start + 1, end + 1)]


def factor_returns(returns, start, end):
    missing = [month_label(m) for m in range(start + 1, end + 1) if m not in returns]
    if missing:
        raise ValueError(f'Missing factor return(s): {", ".join(missing)}')
    return [returns[month] for month in range(start + 1, end + 1)]


def portfolio_returns(first, second, start, rebalance):
    if len(first) != len(second):
        raise ValueError('Portfolio legs must cover the same months')
    first_value = second_value = 0.5
    returns = []
    for month, (ret_first, ret_second) in enumerate(zip(first, second), start + 1):
        prior_total = first_value + second_value
        first_value *= 1 + ret_first
        second_value *= 1 + ret_second
        total = first_value + second_value
        returns.append(total / prior_total - 1)
        if rebalance and month % 12 == 11:
            first_value = second_value = total / 2
    return returns


def metrics(returns, start, initial):
    total = peak = 1.0
    peak_month = worst_peak = worst_trough = start
    drawdown = 0.0
    for month, monthly_return in enumerate(returns, start + 1):
        total *= 1 + monthly_return
        if total > peak:
            peak, peak_month = total, month
        if total / peak - 1 < drawdown:
            drawdown, worst_peak, worst_trough = total / peak - 1, peak_month, month
    return {
        'final_usd': total * initial,
        'total_return': total - 1,
        'cagr': total ** (12 / len(returns)) - 1,
        'month_end_max_drawdown': drawdown,
        'drawdown_peak_month': month_label(worst_peak),
        'drawdown_trough_month': month_label(worst_trough),
    }


def window_metrics(factors, spy, start, end, initial):
    series = {name: factor_returns(returns, start, end) for name, returns in factors.items()}
    dividend, momentum = series['big_high_dividend'], series['big_high_momentum']
    series['annual_50_50'] = portfolio_returns(dividend, momentum, start, True)
    series['hold_50_50'] = portfolio_returns(dividend, momentum, start, False)
    series['SPY'] = price_returns(spy, start, end)
    return {
        'start_month_close': month_label(start), 'end_month_close': month_label(end),
        'start_spy_session': spy[start][0].isoformat(), 'end_spy_session': spy[end][0].isoformat(),
        'month_count': end - start,
        'metrics': {name: metrics(returns, start, initial) for name, returns in series.items()},
    }


def calibration(theory, fund, start, initial):
    if len(theory) != len(fund):
        raise ValueError('Calibration series must cover the same months')
    theory_mean, fund_mean = statistics.mean(theory), statistics.mean(fund)
    theory_deviation = [value - theory_mean for value in theory]
    fund_deviation = [value - fund_mean for value in fund]
    covariance_sum = math.fsum(a * b for a, b in zip(theory_deviation, fund_deviation))
    scale = math.sqrt(math.fsum(a * a for a in theory_deviation) * math.fsum(b * b for b in fund_deviation))
    correlation = covariance_sum / scale
    theoretical_metrics = metrics(theory, start, initial)
    fund_metrics = metrics(fund, start, initial)
    return {
        'correlation': correlation,
        'tracking_error_annualized': statistics.stdev(a - b for a, b in zip(theory, fund))
        * math.sqrt(12),
        'factor_minus_etf_cagr': theoretical_metrics['cagr'] - fund_metrics['cagr'],
        'academic_gross_cagr': theoretical_metrics['cagr'],
        'fund_net_expenses_adjusted_close_cagr': fund_metrics['cagr'],
    }


def run(args):
    cap = month_key(args.cap)
    factors, sources = factor_inputs(args.factor_dir, args.download, args.proxy)
    end = min(cap, *(max(returns) for returns in factors.values()))
    spy_path = args.spy or cached_price(args.market_dir or args.etf_dir, 'SPY')
    spy = month_end_closes(spy_path, 'SPY')
    funds = {}
    sources['SPY'] = source_record(spy_path)
    for ticker in ('SCHD', 'SPMO'):
        path = cached_price(args.etf_dir, ticker)
        funds[ticker] = month_end_closes(path, ticker)
        sources[ticker] = source_record(path)
    for ticker in ('SCHD', 'SPMO', 'SPY'):
        sources[ticker]['data_basis'] = 'Adjusted market close including distributions, after fund expenses'
        sources[ticker]['yahoo_chart_endpoint'] = f'https://query1.finance.yahoo.com/v8/finance/chart/{ticker}'
    trailing = {
        str(years): window_metrics(factors, spy, end - 12 * years, end, args.initial)
        for years in PERIOD_YEARS
    }
    decades = {
        f'{first}/{last}': window_metrics(factors, spy, month_key(first), month_key(last), args.initial)
        for first, last in zip(DECADE_BOUNDARIES, DECADE_BOUNDARIES[1:])
        if month_key(last) <= end
    }
    stress = {
        name: window_metrics(factors, spy, month_key(first), month_key(last), args.initial)
        for name, (first, last) in STRESS_WINDOWS.items()
        if month_key(last) <= end
    }
    start = month_key(CALIBRATION_START)
    dividend = factor_returns(factors['big_high_dividend'], start, end)
    momentum = factor_returns(factors['big_high_momentum'], start, end)
    schd = price_returns(funds['SCHD'], start, end)
    spmo = price_returns(funds['SPMO'], start, end)
    comparisons = {
        'big_high_dividend_vs_SCHD': calibration(dividend, schd, start, args.initial),
        'big_high_momentum_vs_SPMO': calibration(momentum, spmo, start, args.initial),
    }
    for name, rebalance in (('annual_50_50', True), ('hold_50_50', False)):
        comparisons[name] = calibration(portfolio_returns(dividend, momentum, start, rebalance),
                                        portfolio_returns(schd, spmo, start, rebalance),
                                        start, args.initial)
    return {
        'initial_usd': args.initial,
        'end_cap_month': args.cap,
        'common_end_month': month_label(end),
        'sources': sources,
        'method': {
            'factor_series': 'Value-weighted long-only academic total returns, gross of fees, trading costs and taxes.',
            'fund_series': 'Yahoo adjusted market closes, not official NAV returns. Fund expenses are embedded.',
            'allocation': 'Each window starts with equal allocations at its anchor month close. Annual strategy resets to 50/50 after applying December returns. Hold strategy lets leg weights drift. Academic legs still follow their own stock selection and reconstitution.',
            'tracking_error': 'Sample standard deviation of monthly factor minus ETF returns, multiplied by sqrt(12).',
            'calendar': 'Last observed adjusted close in the final four calendar days of a month. Missing required months are errors. The first month is an anchor with zero earned returns.',
        },
        'trailing_years': trailing,
        'nonoverlapping_decades': decades,
        'stress_windows': stress,
        'calibration': {
            'start_month_close': month_label(start), 'end_month_close': month_label(end),
            'start_etf_sessions': {ticker: funds[ticker][start][0].isoformat() for ticker in funds},
            'end_etf_sessions': {ticker: funds[ticker][end][0].isoformat() for ticker in funds},
            'month_count': end - start, 'comparisons': comparisons,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--etf-dir', type=Path, required=True, help='Frozen SCHD/SPMO cache directory')
    parser.add_argument('--factor-dir', type=Path, required=True, help='Original French data directory')
    parser.add_argument('--market-dir', type=Path, help='Look for SPY here instead of --etf-dir')
    parser.add_argument('--spy', type=Path, help='SPY chart JSON or date/adj_close CSV path')
    parser.add_argument('--download', action='store_true', help='Download missing French archives using curl')
    parser.add_argument('--proxy', help='Pass proxy URL to curl (curl also uses environment proxy variables)')
    parser.add_argument('--cap', default=DEFAULT_CAP, help='Latest complete month permitted (YYYY-MM)')
    parser.add_argument('--initial', type=float, default=10_000.0, help='Initial dollars at the anchor month close')
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('factor-results.json'))
    args = parser.parse_args()
    if not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])', args.cap):
        parser.error('--cap must be YYYY-MM')
    if not math.isfinite(args.initial) or args.initial <= 0:
        parser.error('--initial must be positive and finite')
    try:
        result = run(args)
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        parser.exit(1, f'{exc}\n')
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    print(f'{args.output}: through {result["common_end_month"]}')


if __name__ == '__main__':
    main()
