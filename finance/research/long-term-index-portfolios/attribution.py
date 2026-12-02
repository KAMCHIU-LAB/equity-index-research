"""Attribute ETF monthly total returns to VOO and French U.S. equity factors."""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import f, t

from backtest import portfolio_curve, parse_prices


HERE = Path(__file__).resolve().parent
TICKERS = ('SCHD', 'SPMO', 'VOO')
BASKET = 'SCHD_SPMO_annual'
FTPS = 'https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/'
FF5 = 'F-F_Research_Data_5_Factors_2x3_CSV.zip'
MOM = 'F-F_Momentum_Factor_CSV.zip'
STYLE = ('SMB', 'HML', 'RMW', 'CMA', 'Mom')
PRIMARY_LAG, ALTERNATE_LAG = 3, 6
ROLLING_MONTHS = 60


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def month_key(day):
    return day.strftime('%Y-%m')


def assert_consecutive(months):
    indices = [int(month[:4]) * 12 + int(month[5:]) for month in months]
    if len(indices) < ROLLING_MONTHS or any(b != a + 1 for a, b in zip(indices, indices[1:])):
        raise ValueError('At least 60 consecutive common months are required.')


def factor_csv(path, headers):
    raw = path.read_bytes()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        files = [name for name in archive.namelist() if name.lower().endswith('.csv')]
        if len(files) != 1:
            raise ValueError(f'{path.name}: expected one CSV')
        lines = archive.read(files[0]).decode('utf-8-sig').splitlines()
    release = re.search(r'(20\d{4}) CRSP database', lines[0])
    rows = {}
    in_monthly_table = False
    for fields in csv.reader(lines):
        values = [field.strip() for field in fields]
        if values == ['', *headers]:
            if in_monthly_table:
                break
            in_monthly_table = True
            continue
        if not in_monthly_table:
            continue
        if not values or not re.fullmatch(r'\d{4}(?:0[1-9]|1[0-2])', values[0]):
            break
        month = values[0][:4] + '-' + values[0][4:]
        numeric = [float(value) for value in values[1:]]
        if (len(numeric) != len(headers) or month in rows or
                any(not math.isfinite(value) or value in (-99.99, -999) for value in numeric)):
            raise ValueError(f'{path.name}: invalid observation for {month}')
        rows[month] = {name: value / 100 for name, value in zip(headers, numeric)}
    if not rows or not release:
        raise ValueError(f'{path.name}: missing monthly observations or CRSP vintage')
    return rows, {'url': FTPS + path.name, 'sha256': sha256(raw),
                  'vintage': release.group(1), 'last_month': max(rows)}


def etf_monthly_returns(price_dir):
    market, hashes = {}, {}
    for symbol in TICKERS:
        raw = (price_dir / f'{symbol}.json').read_bytes()
        market[symbol] = parse_prices(symbol, raw)
        hashes[symbol] = sha256(raw)
    dates = tuple(market['VOO'])
    if any(tuple(market[symbol]) != dates for symbol in TICKERS):
        raise ValueError('Daily ETF closing dates differ.')
    month_end = {month_key(day): i for i, day in enumerate(dates)}
    months, ends = tuple(month_end), tuple(month_end.values())
    if dates[0].isoformat() != '2015-10-12' or dates[-1].isoformat() != '2026-11-30':
        raise ValueError('Use the parent study dates 2015-10-12 to 2026-11-30.')
    prices = {symbol: [market[symbol][day] for day in dates] for symbol in TICKERS}
    weights = {'SCHD': 0.5, 'SPMO': 0.5}
    prices[BASKET], trades = portfolio_curve(dates, market, weights, 'annual')
    monthly = {symbol: np.array([path[b] / path[a] - 1 for a, b in zip(ends, ends[1:])])
               for symbol, path in prices.items()}

    # Independent month-by-month balance accounting without the daily share replay.
    balances = np.array([0.5 * prices[symbol][ends[0]] / prices[symbol][0] for symbol in TICKERS[:2]])
    independent = []
    for i, month in enumerate(months[1:]):
        before = balances.sum()
        balances *= np.array([1 + monthly[symbol][i] for symbol in TICKERS[:2]])
        independent.append(balances.sum() / before - 1)
        if month.endswith('-12'):
            balances[:] = balances.sum() / 2
    np.testing.assert_allclose(monthly[BASKET], independent, rtol=0, atol=4e-14)
    return (
        months[1:], monthly,
        {'symbols': {symbol: {'source': f'https://finance.yahoo.com/quote/{symbol}/history/',
                              'sha256_raw': hashes[symbol]} for symbol in TICKERS},
         'first_daily_close': str(dates[0]), 'last_daily_close': str(dates[-1]),
         'first_month_base_close': str(dates[ends[0]]), 'daily_price_count': len(dates),
         'annual_rebalance_dates': trades},
    )


def hac_fit(y, factors, names, lag):
    x = np.column_stack((np.ones(len(y)), factors))
    n, k = x.shape
    coefficient, _, rank, _ = np.linalg.lstsq(x, y, rcond=None)
    if rank != k or n <= k or lag >= n:
        raise ValueError('Rank-deficient or too short regression.')
    residual = y - x @ coefficient
    score = x * residual[:, None]
    meat = score.T @ score
    for distance in range(1, lag + 1):
        lagged = score[distance:].T @ score[:-distance]
        meat += (1 - distance / (lag + 1)) * (lagged + lagged.T)
    inverse = np.linalg.inv(x.T @ x)
    cov = (n / (n - k)) * (inverse @ meat @ inverse)
    stderr = np.sqrt(np.diag(cov))
    half_width = t.ppf(0.975, n - k) * stderr
    terms = {}
    for i, name in enumerate(('alpha', *names)):
        terms[name] = {'estimate': float(coefficient[i]), 'hac_se': float(stderr[i]),
                       'ci95': [float(coefficient[i] - half_width[i]),
                                float(coefficient[i] + half_width[i])]}
    centered = y - y.mean()
    r2 = 1 - float(residual @ residual) / float(centered @ centered)
    contributions = dict(zip(names, (coefficient[1:] * factors.mean(axis=0)).tolist()))
    np.testing.assert_allclose(coefficient[0] + sum(contributions.values()), y.mean(), atol=1e-13)
    return ({'n': n, 'hac_lag_months': lag, 'r2': r2,
             'adjusted_r2': 1 - (1 - r2) * (n - 1) / (n - k), 'terms': terms,
             'alpha_annual_arithmetic': float(coefficient[0] * 12),
             'alpha_annual_ci95': [value * 12 for value in terms['alpha']['ci95']],
             'monthly_mean_target': float(y.mean()), 'monthly_mean_contributions': contributions},
            coefficient, cov)


def check_hac(y, factors, lag, coefficients, covariance):
    x = np.column_stack((np.ones(len(y)), factors))
    projection = np.linalg.pinv(x)
    reference = projection @ y
    residual = y - x @ reference
    periods = np.arange(len(y))
    distance = np.abs(periods[:, None] - periods[None, :])
    kernel = np.maximum(1 - distance / (lag + 1), 0)
    weighted_projection = projection * residual
    reference_cov = len(y) / (len(y) - x.shape[1]) * (
        weighted_projection @ kernel @ weighted_projection.T)
    np.testing.assert_allclose(coefficients, reference, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(covariance, reference_cov, rtol=1e-11, atol=1e-12)


def wald_block(coefficient, covariance, start, n):
    tested = coefficient[start:]
    block = covariance[start:, start:]
    statistic = float(tested @ np.linalg.solve(block, tested) / len(tested))
    return {'f': statistic, 'df': [len(tested), n - len(coefficient)],
            'p': float(f.sf(statistic, len(tested), n - len(coefficient)))}


def rolling_summary(y, factors, names, months):
    stats = defaultdict(list)
    for end in range(ROLLING_MONTHS, len(months) + 1):
        index = slice(end - ROLLING_MONTHS, end)
        fit, _, _ = hac_fit(y[index], factors[index], names, PRIMARY_LAG)
        stats['alpha_annual_arithmetic'].append(fit['alpha_annual_arithmetic'])
        stats['r2'].append(fit['r2'])
        for name in names:
            stats[name].append(fit['terms'][name]['estimate'])
    return {'window_months': ROLLING_MONTHS, 'n_windows': len(stats['r2']),
            'first_window_end': months[ROLLING_MONTHS - 1], 'last_window_end': months[-1],
            'negative_alpha_windows': sum(value < 0 for value in stats['alpha_annual_arithmetic']),
            'ranges': {name: {'first': values[0], 'last': values[-1], 'min': min(values),
                              'median': float(np.median(values)), 'max': max(values)}
                       for name, values in stats.items()}}


def regression_set(y, market, market_name, style, months):
    x = np.column_stack((market, style))
    names = (market_name, *STYLE)
    market_only, _, _ = hac_fit(y, x[:, :1], names[:1], PRIMARY_LAG)
    ff5, b5, c5 = hac_fit(y, x[:, :-1], names[:-1], PRIMARY_LAG)
    full, b6, c6 = hac_fit(y, x, names, PRIMARY_LAG)
    alternate, b_alt, c_alt = hac_fit(y, x, names, ALTERNATE_LAG)
    check_hac(y, x, PRIMARY_LAG, b6, c6)
    check_hac(y, x, ALTERNATE_LAG, b_alt, c_alt)
    split = {}
    for period, mask in {'through_2020': np.array([month < '2021-01' for month in months]),
                         'from_2021': np.array([month >= '2021-01' for month in months])}.items():
        fit, _, _ = hac_fit(y[mask], x[mask], names, PRIMARY_LAG)
        split[period] = {'start': np.array(months)[mask][0], 'end': np.array(months)[mask][-1],
                         'fit': fit}
    return {'market_only': market_only, 'plus_ff_styles': ff5, 'plus_momentum': full,
            'plus_momentum_lag6': alternate,
            'style_block_given_market': wald_block(b5, c5, 2, len(y)),
            'momentum_given_market_and_styles': wald_block(b6, c6, 6, len(y)),
            'rolling_full_60m': rolling_summary(y, x, names, months), 'split_full': split}


def market_regime(returns, reference, months):
    down = reference < 0
    if not down.any() or down.all():
        raise ValueError('Need both up and down benchmark months.')
    active = returns[down] - reference[down]
    worst = int(np.argmin(active))
    return {'n': int(down.sum()), 'mean_portfolio': float(returns[down].mean()),
            'mean_reference': float(reference[down].mean()), 'mean_active': float(active.mean()),
            'positive_active_months': int((active > 0).sum()),
            'worst_active': float(active[worst]), 'worst_active_month': np.array(months)[down][worst],
            'mean_active_other_months': float((returns[~down] - reference[~down]).mean())}


def cagr(returns):
    return float(np.expm1(np.log1p(returns).mean() * 12))


def run(price_dir, factor_dir):
    etf_months, etf, prices_source = etf_monthly_returns(price_dir)
    ff, ff_source = factor_csv(factor_dir / FF5, ('Mkt-RF', *STYLE[:-1], 'RF'))
    momentum, mom_source = factor_csv(factor_dir / MOM, ('Mom',))
    if ff_source['vintage'] != mom_source['vintage']:
        raise ValueError('FF5 and momentum must use the same CRSP release vintage.')
    mask = np.array([month in ff and month in momentum for month in etf_months])
    months = tuple(np.array(etf_months)[mask])
    assert_consecutive(months)
    if months[0] != etf_months[0]:
        raise ValueError('Factor inputs are missing the beginning of the common ETF window.')
    mkt = np.array([ff[month]['Mkt-RF'] for month in months])
    rf = np.array([ff[month]['RF'] for month in months])
    style = np.array([[ff[month][name] for name in STYLE[:-1]] + [momentum[month]['Mom']]
                      for month in months])
    academic = mkt + rf
    voo = etf['VOO'][mask]
    analytics = {}
    for symbol, full_returns in etf.items():
        returns = full_returns[mask]
        academic_fit = regression_set(returns - rf, mkt, 'Mkt-RF', style, months)
        active = returns - voo
        entry = {'common_window_cagr': cagr(returns), 'etf_only_cagr': cagr(full_returns),
                 'common_monthly_tracking_error_annualized': float(active.std(ddof=1) * np.sqrt(12)),
                 'common_active_mean_annual_arithmetic': float(12 * active.mean()),
                 'academic_factor_regression': academic_fit,
                 'down_months_voo': market_regime(returns, voo, months),
                 'down_months_academic': market_regime(returns, academic, months),
                 'down_months_voo_full_etf': market_regime(full_returns, etf['VOO'], etf_months)}
        full_fit = academic_fit['plus_momentum']
        active_contributions = full_fit['monthly_mean_contributions'].copy()
        active_contributions['Mkt-RF'] -= float(mkt.mean())
        np.testing.assert_allclose(full_fit['terms']['alpha']['estimate'] + sum(active_contributions.values()),
                                   (returns - academic).mean(), atol=1e-13)
        entry['academic_active_arithmetic_attribution'] = active_contributions
        if symbol != 'VOO':
            entry['voo_active_factor_regression'] = regression_set(active, voo - rf, 'VOO-RF', style, months)
        analytics[symbol] = entry

    def correlation(keep):
        schd, spmo, voo_slice = (etf[symbol][keep] for symbol in TICKERS)
        return {'n': len(schd), 'absolute_returns': float(np.corrcoef(schd, spmo)[0, 1]),
                'active_vs_voo': float(np.corrcoef(schd - voo_slice, spmo - voo_slice)[0, 1])}

    return {'regression_window': {'start': months[0], 'end': months[-1], 'n': len(months)},
            'etf_only_window': {'start': etf_months[0], 'end': etf_months[-1], 'n': len(etf_months)},
            'input_sources': {'etf': prices_source, 'ff5': ff_source, 'momentum': mom_source},
            'benchmarks': {'academic_cagr': cagr(academic), 'voo_common_cagr': cagr(voo)},
            'portfolios': analytics,
            'two_legs_correlations': {'common_months': correlation(mask),
                                      'full_etf_months': correlation(slice(None)),
                                      'voo_down_full_etf_months': correlation(etf['VOO'] < 0)},
            'checks': {'monthly_annual_rebalanced_portfolio_independent': True,
                       'full_hac_both_lags_independent_bartlett_kernel': True,
                       'arithmetic_attribution_identity': True}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--price-dir', type=Path, required=True, help='Original Yahoo cache directory')
    parser.add_argument('--factor-dir', type=Path, required=True, help='Two French monthly source ZIP files')
    parser.add_argument('--output', type=Path, default=HERE / 'attribution-results.json')
    args = parser.parse_args()
    output = run(args.price_dir, args.factor_dir)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    print(json.dumps({'regression_window': output['regression_window'], 'checks': output['checks']}))
