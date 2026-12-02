#!/usr/bin/env python3
"""Test annual SPY and French style allocations over September 1996–September 2026."""

import argparse
import json
import math
import subprocess
import zipfile
from pathlib import Path

from factor_study import (
    DECADE_BOUNDARIES,
    factor_inputs,
    factor_returns,
    metrics,
    month_end_closes,
    month_key,
    month_label,
    price_returns,
    source_record,
)


SLEEVE_PERCENTS = (0, 10, 20, 40, 60, 100)
ROLLING_YEARS = (3, 5, 10)
ASSETS = ('SPY', 'big_high_dividend', 'big_high_momentum')
INITIAL_USD = 10_000.0
TIE_TOLERANCE = 1e-12


def portfolio_path(asset_returns, target, start):
    positions = list(target)
    wealth = [1.0]
    for month, returns in enumerate(asset_returns, start + 1):
        positions = [balance * (1 + change) for balance, change in zip(positions, returns)]
        total = sum(positions)
        wealth.append(total)
        if month % 12 == 11:
            positions = [total * weight for weight in target]
    return wealth


def curve_returns(wealth):
    return [current / previous - 1 for previous, current in zip(wealth, wealth[1:])]


def longest_underwater(relative, start):
    peak_index = 0
    longest = {'months_underwater': 0, 'peak_month': None, 'first_underwater_month': None,
               'last_underwater_month': None, 'recovery_month': None}
    last_index = len(relative) - 1
    for index, value in enumerate(relative[1:], 1):
        peak = relative[peak_index]
        recovered = value >= peak or math.isclose(value, peak, rel_tol=TIE_TOLERANCE)
        if not recovered and index != last_index:
            continue
        last_underwater = index - int(recovered)
        duration = last_underwater - peak_index
        if duration > longest['months_underwater']:
            longest = {
                'months_underwater': duration,
                'peak_month': month_label(start + peak_index),
                'first_underwater_month': month_label(start + peak_index + 1),
                'last_underwater_month': month_label(start + last_underwater),
                'recovery_month': month_label(start + index) if recovered else None,
            }
        if recovered:
            peak_index = index
    return longest


def summarize(wealth, spy, start):
    absolute = metrics(curve_returns(wealth), start, INITIAL_USD)
    relative = [value / base for value, base in zip(wealth, spy)]
    relative_metrics = metrics(curve_returns(relative), start, 1.0)
    spy_cagr = (spy[-1] / spy[0]) ** (12 / (len(spy) - 1)) - 1
    return {
        **absolute,
        'spy_cagr': spy_cagr,
        'portfolio_minus_spy_cagr': absolute['cagr'] - spy_cagr,
        'relative_wealth_end': relative[-1],
        'relative_annualized_return': relative_metrics['cagr'],
        'relative_month_end_max_drawdown': relative_metrics['month_end_max_drawdown'],
        'relative_drawdown_peak_month': relative_metrics['drawdown_peak_month'],
        'relative_drawdown_trough_month': relative_metrics['drawdown_trough_month'],
        'longest_relative_underwater': longest_underwater(relative, start),
    }


def rolling_windows(wealth, spy, start, years):
    span = 12 * years
    windows = []
    for left in range(len(wealth) - span):
        right = left + span
        growth = wealth[right] / wealth[left]
        spy_growth = spy[right] / spy[left]
        ratio = growth / spy_growth
        portfolio_cagr = growth ** (1 / years) - 1
        spy_cagr = spy_growth ** (1 / years) - 1
        windows.append({
            'start_month_close': month_label(start + left),
            'end_month_close': month_label(start + right),
            'relative_growth_ratio': ratio,
            'relative_annualized_return': ratio ** (1 / years) - 1,
            'portfolio_minus_spy_cagr': portfolio_cagr - spy_cagr,
            'portfolio_cagr': portfolio_cagr,
            'spy_cagr': spy_cagr,
        })
    ties = sum(math.isclose(row['relative_growth_ratio'], 1.0, rel_tol=0, abs_tol=TIE_TOLERANCE)
               for row in windows)
    wins = sum(row['relative_growth_ratio'] > 1 + TIE_TOLERANCE for row in windows)
    return {
        'windows': len(windows), 'wins': wins, 'ties': ties, 'losses': len(windows) - wins - ties,
        'win_rate': wins / len(windows),
        'worst_relative_annualized': min(windows, key=lambda row: row['relative_annualized_return']),
        'worst_portfolio_minus_spy_cagr': min(windows, key=lambda row: row['portfolio_minus_spy_cagr']),
    }


def build(factor_dir, spy_path, download, proxy):
    factors, sources = factor_inputs(factor_dir, download, proxy)
    closes = month_end_closes(spy_path, 'SPY')
    sources['SPY'] = {
        **source_record(spy_path),
        'data_basis': 'Yahoo dividend- and split-adjusted market closes, after fund expenses.',
        'yahoo_chart_endpoint': 'https://query1.finance.yahoo.com/v8/finance/chart/SPY',
    }
    boundaries = [month_key(month) for month in DECADE_BOUNDARIES]
    start, end = boundaries[0], boundaries[-1]
    returns = zip(price_returns(closes, start, end),
                  factor_returns(factors['big_high_dividend'], start, end),
                  factor_returns(factors['big_high_momentum'], start, end))
    monthly_returns = list(returns)
    spy_target = (1.0, 0.0, 0.0)
    spy = portfolio_path(monthly_returns, spy_target, start)
    strategies = {}
    for percent in SLEEVE_PERCENTS:
        fraction = percent / 100
        target = (1 - fraction, fraction / 2, fraction / 2)
        wealth = portfolio_path(monthly_returns, target, start)
        decades = {}
        for left, right in zip(boundaries, boundaries[1:]):
            decade_returns = monthly_returns[left - start:right - start]
            segment = portfolio_path(decade_returns, target, left)
            comparator = portfolio_path(decade_returns, spy_target, left)
            decades[f'{month_label(left)}/{month_label(right)}'] = summarize(segment, comparator, left)
        strategies[str(percent)] = {
            'target_weights': dict(zip(ASSETS, target)),
            'whole_period': summarize(wealth, spy, start),
            'independent_decades': decades,
            'rolling_month_end': {str(years): rolling_windows(wealth, spy, start, years)
                                  for years in ROLLING_YEARS},
        }
    return {
        'start_month_close': month_label(start), 'end_month_close': month_label(end),
        'start_spy_session': closes[start][0].isoformat(), 'end_spy_session': closes[end][0].isoformat(),
        'month_count': end - start, 'initial_usd': INITIAL_USD, 'sources': sources,
        'method': {
            'factor_series': 'Long-only value-weighted French portfolios, gross of fees and trading costs. These are academic style scenarios with their own stock selection and reconstitution.',
            'spy_series': 'SPY adjusted market close series with distributions reinvested and fund expenses embedded. All results use nominal USD, pre-tax, and exclude portfolio trading costs.',
            'allocation': 'The total satellite percentage is split equally between the two academic portfolios. New capital starts at target weights. After December returns, restore all three target weights for January onward.',
            'independent_decades': 'Each fixed ten-year segment starts again with new capital and target weights at the first month-end. Adjacent segments share an anchor date but no return months.',
            'rolling': 'Take all same-date 36/60/120-month slices of the continuously rebalanced path. Each opening month-end inherits the allocation in the existing path, which may have drifted since the previous December close. No extra rebalancing is applied at the opening close. Wins use a relative growth ratio greater than 1 by more than 1e-12. Exact or tolerance ties count separately and stay in the denominator. Windows overlap.',
            'relative_return': 'Relative wealth is strategy wealth divided by SPY wealth. Relative annualized return is the CAGR of that ratio. The strategy CAGR less the SPY CAGR is also reported as a distinct statistic.',
            'relative_drawdown': 'Measure relative wealth against its own past peak at each month-end. Longest underwater counts consecutive month-ends below that peak; a recovery close is excluded. A null recovery means the spell is unfinished if the duration is positive.',
        },
        'strategies': strategies,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--factor-dir', required=True, type=Path, help='Original French archives directory')
    parser.add_argument('--spy', required=True, type=Path, help='SPY chart JSON or date/adj_close CSV path')
    parser.add_argument('--download', action='store_true', help='Download missing French archives with curl')
    parser.add_argument('--proxy', help='Optional proxy URL passed to curl')
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('style-proxy-results.json'))
    args = parser.parse_args()
    try:
        result = build(args.factor_dir, args.spy, args.download, args.proxy)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    except (OSError, ValueError, KeyError, IndexError, subprocess.CalledProcessError, zipfile.BadZipFile) as error:
        parser.exit(1, f'{parser.prog}: {error}\n')


if __name__ == '__main__':
    main()
