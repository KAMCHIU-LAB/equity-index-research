#!/usr/bin/env python3
"""Measure forward ten-year real returns and a time-held-out CAPE model."""

import argparse
import hashlib
import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path

import xlrd


SOURCE_URL = 'https://shillerdata.com/'
HORIZON = 120
HOLDOUT_START = '1990-01'
BINS = (('<15', 0, 15), ('15–<20', 15, 20), ('20–<25', 20, 25),
        ('25–<30', 25, 30), ('30–<35', 30, 35), ('≥35', 35, math.inf))
HERE = Path(__file__).resolve().parent
DEFAULT_XLS = HERE.parents[2] / 'raw' / 'shiller.xls'


@dataclass(frozen=True)
class Month:
    month: int
    price: float
    dividend: float
    earnings: float
    cpi: float
    real_total: float
    cape: float | None
    cached_forward: float | None


@dataclass(frozen=True)
class Window:
    start: int
    end: int
    cape: float
    real_cagr: float


def month_key(year, month):
    if not 1 <= month <= 12:
        raise ValueError(f'Invalid calendar month: {year}-{month}')
    return year * 12 + month - 1


def month_label(month):
    year, month_of_year = divmod(month, 12)
    return f'{year:04d}-{month_of_year + 1:02d}'


def finite_number(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def read_months(path):
    sheet = xlrd.open_workbook(str(path)).sheet_by_name('Data')
    header = next((i for i in range(sheet.nrows) if sheet.cell_value(i, 0) == 'Date'), None)
    columns = {0: 'Date', 1: 'P', 2: 'D', 3: 'E', 4: 'CPI', 9: 'Price', 12: 'CAPE', 19: 'Real Return'}
    if header is None or any(sheet.cell_value(header, col) != value for col, value in columns.items()):
        raise ValueError('Unexpected Shiller Data sheet columns')
    rows = []
    for index in range(header + 1, sheet.nrows):
        row = sheet.row_values(index)
        if not finite_number(row[0]):
            continue
        year, month = divmod(round(row[0] * 100), 100)
        date = month_key(year, month)
        if not all(finite_number(row[col]) for col in (1, 2, 3, 4, 9)):
            continue
        price, dividend, earnings, cpi, real_total = (row[col] for col in (1, 2, 3, 4, 9))
        if min(price, cpi, real_total) <= 0 or dividend < 0:
            raise ValueError(f'Invalid source values in {month_label(date)}')
        cape = float(row[12]) if finite_number(row[12]) else None
        forward = float(row[19]) if finite_number(row[19]) else None
        if rows and rows[-1].month + 1 != date:
            raise ValueError(f'Gap or duplicate month before {month_label(date)}')
        rows.append(Month(date, price, dividend, earnings, cpi, real_total, cape, forward))
    if len(rows) <= 2 * HORIZON or rows[-1].cape is None:
        raise ValueError('Insufficient complete Shiller data or missing latest complete CAPE')
    return rows


def make_windows(rows):
    windows = []
    eps = [row.earnings / row.cpi for row in rows]
    for first, last in zip(rows, rows[1:]):
        expected = (last.price + last.dividend / 12) / first.price * first.cpi / last.cpi
        if not math.isclose(last.real_total / first.real_total, expected, rel_tol=1e-8):
            raise ValueError(f'Official real-total-return index mismatch at {month_label(last.month)}')
    for index, start in enumerate(rows[HORIZON:], HORIZON):
        cape = start.price / start.cpi / statistics.mean(eps[index - HORIZON:index])
        if start.cape is None or not math.isclose(start.cape, cape, rel_tol=1e-8):
            raise ValueError(f'Official CAPE mismatch at {month_label(start.month)}')
        if index + HORIZON >= len(rows):
            continue
        end = rows[index + HORIZON]
        real_cagr = (end.real_total / start.real_total) ** (12 / HORIZON) - 1
        if start.cached_forward is not None and not math.isclose(start.cached_forward, real_cagr, abs_tol=1e-8):
            raise ValueError(f'Official ten-year annualized real return mismatch at {month_label(start.month)}')
        windows.append(Window(start.month, end.month, cape, real_cagr))
    return windows


def percentile(values, probability):
    values = sorted(values)
    position = probability * (len(values) - 1)
    left = math.floor(position)
    right = math.ceil(position)
    return values[left] + (position - left) * (values[right] - values[left])


def distribution(windows):
    values = [row.real_cagr for row in windows]
    if not values:
        return {'n': 0}
    return {
        'n': len(values), 'first_start': month_label(windows[0].start),
        'last_start': month_label(windows[-1].start),
        'mean': statistics.mean(values), 'median': statistics.median(values),
        'p10': percentile(values, 0.10), 'p90': percentile(values, 0.90),
        'min': min(values), 'max': max(values), 'negative_n': sum(value < 0 for value in values),
    }


def high_cape_episodes(windows, threshold):
    episodes = []
    for row in windows:
        if row.cape < threshold:
            continue
        if not episodes or row.start != episodes[-1][-1].start + 1:
            episodes.append([])
        episodes[-1].append(row)
    return [{**distribution(episode), 'max_cape': max(row.cape for row in episode)}
            for episode in episodes]


def score(windows, intercept, slope):
    if not windows:
        return {'n': 0}
    errors = [intercept + slope * math.log(row.cape) - row.real_cagr for row in windows]
    squared_error = math.fsum(error * error for error in errors)
    return {'n': len(windows), 'rmse': math.sqrt(squared_error / len(windows)),
            'mae': statistics.mean(abs(error) for error in errors), 'bias': statistics.mean(errors)}


def holdout(windows):
    year, month = map(int, HOLDOUT_START.split('-'))
    cutoff = month_key(year, month)
    train = [row for row in windows if row.end < cutoff]
    test = [row for row in windows if row.start >= cutoff]
    if not train or not test:
        raise ValueError('Insufficient data for fixed time holdout')
    values = [row.real_cagr for row in train]
    base = statistics.mean(values)
    log_cape = [math.log(row.cape) for row in train]
    xbar = statistics.mean(log_cape)
    slope = math.fsum((x - xbar) * (y - base) for x, y in zip(log_cape, values)) / math.fsum(
        (x - xbar) ** 2 for x in log_cape
    )
    intercept = base - slope * xbar
    groups = {}
    for name, group in (('all_holdout', test), ('cape_ge_30', [row for row in test if row.cape >= 30])):
        baseline = score(group, base, 0)
        model = score(group, intercept, slope)
        groups[name] = {'baseline': baseline, 'log_cape': model}
        if group:
            groups[name]['r2_vs_baseline'] = 1 - (model['rmse'] / baseline['rmse']) ** 2
    return {
        'train_start': month_label(train[0].start), 'train_last_start': month_label(train[-1].start),
        'train_last_label_end': month_label(train[-1].end), 'train_n': len(train),
        'train_max_cape': max(row.cape for row in train),
        'embargoed_n': len(windows) - len(train) - len(test),
        'test_first_start': month_label(test[0].start), 'test_last_start': month_label(test[-1].start),
        'baseline_training_mean': base, 'log_cape_intercept': intercept, 'log_cape_slope': slope,
        'scores': groups,
    }


def build(path):
    rows = read_months(path)
    first, last = rows[0], rows[-1]
    windows = make_windows(rows)
    grid = windows[::HORIZON]
    return {
        'source': {'url': SOURCE_URL, 'file': path.name, 'sheet': 'Data',
                   'sha256': hashlib.sha256(path.read_bytes()).hexdigest()},
        'source_first_complete_month': month_label(first.month),
        'latest_complete_month': {'month': month_label(last.month), 'classic_cape': last.cape},
        'window_months': HORIZON,
        'method': {
            'cape': 'Real stock price divided by mean real earnings over the preceding 120 months, excluding the observation month. Classic CAPE, separate from TR CAPE.',
            'forward_return': 'Shiller real total-return index J[t+120] / J[t] raised to 1/10, minus 1. Includes dividends and source CPI. Nominal market price is the monthly average of daily closes.',
            'cutoff': 'Require numeric price, dividend, earnings, CPI and real total-return index. Do not extend into incomplete rows or estimate missing inputs.',
            'quantiles': 'Linear interpolation between sorted observations, with rank p*(N-1). Monthly starting observations overlap.',
            'time_holdout': 'Fit mean and OLS using only ten-year labels ending before 1990-01. Freeze the fit and forecast 1990-01 onward. This retrospective-vintage comparison does not establish point-in-time input availability.',
        },
        'all': distribution(windows),
        'fixed_cape_bins': {label: distribution([row for row in windows if low <= row.cape < high])
                            for label, low, high in BINS},
        'high_cape_start_episodes': {str(level): high_cape_episodes(windows, level) for level in (30, 35)},
        'one_nonoverlapping_grid': {'first_start': month_label(grid[0].start),
                                    'windows': [{'start': month_label(row.start), 'end': month_label(row.end),
                                                 'cape': row.cape, 'real_cagr': row.real_cagr} for row in grid]},
        'holdout': holdout(windows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--xls', type=Path, default=DEFAULT_XLS, help='Frozen Shiller .xls workbook')
    parser.add_argument('--output', type=Path, default=HERE / 'cape-results.json')
    args = parser.parse_args()
    try:
        result = build(args.xls)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    except (OSError, ValueError, xlrd.XLRDError) as error:
        parser.exit(1, f'{parser.prog}: {error}\n')


if __name__ == '__main__':
    main()
