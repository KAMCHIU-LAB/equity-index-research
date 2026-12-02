"""Measure long-only momentum after US market drawdowns and subsequent rebounds."""
import argparse
import json
from datetime import date
from pathlib import Path
from statistics import median

from backtest import END, parse_prices
from factor_study import FACTORS, FRENCH, month_end_closes, month_label, read_french_monthly, source_record


def episodes(prices, threshold):
    """Group first breaches until the market regains its preceding closing high."""
    peak = low = 0
    signal = None
    for i, price in enumerate(prices):
        if price >= prices[peak]:
            if signal is not None:
                yield peak, signal, low, i
            peak = low = i
            signal = None
        else:
            if price < prices[low]:
                low = i
            if signal is None and price / prices[peak] <= 1 - threshold:
                signal = i
    if signal is not None:
        yield peak, signal, low, None


def compare(labels, market, fund, start, length):
    end = start + length
    if end >= len(labels):
        return None
    a, b = market[end] / market[start] - 1, fund[end] / fund[start] - 1
    catchup = None
    if b < a:
        catchup = next((labels[i] for i in range(end + 1, len(labels))
                        if fund[i] / fund[start] >= market[i] / market[start]), None)
    return dict(end=labels[end], market=a, momentum=b, gap=b-a,
                catchup_after_window_if_lagging=catchup)


def panel(labels, market, fund, short, long, threshold):
    rows = []
    excluded = []
    for peak, signal, low, recovery in episodes(market, threshold):
        if fund[signal] is None:
            excluded.append(labels[signal])
            continue
        row = dict(peak=labels[peak], signal=labels[signal], low=labels[low],
                   deepest=market[low]/market[peak]-1,
                   recovered=labels[recovery] if recovery is not None else None)
        for name, index in [('signal', signal), ('low', low)]:
            # An unfinished episode's ultimate low cannot yet be identified.
            completed = name == 'signal' or recovery is not None
            for interval, length in [('short', short), ('long', long)]:
                row[name+'_'+interval] = compare(labels, market, fund, index, length) if completed else None
        rows.append(row)
    groups = {}
    for name in ('signal', 'low'):
        measured = [r[name+'_long'] for r in rows if r[name+'_long'] is not None]
        for group, subset in [('all', measured), ('fast', [r for r in measured if r['market'] >= .10]),
                              ('other', [r for r in measured if r['market'] < .10])]:
            gaps = [r['gap'] for r in subset]
            groups[name+'_'+group] = dict(n=len(gaps), lagged=sum(x < 0 for x in gaps),
                                           median_gap=median(gaps) if gaps else None,
                                           worst_gap=min(gaps) if gaps else None)
    return dict(events=rows, excluded_unavailable_momentum_at_signal=excluded, groups=groups)


def build(etf, history):
    paths = [etf / (s+'.json') for s in ('VOO','SPMO')]
    market, fund = [parse_prices(p.stem, p.read_bytes(), date(1990,1,1), END) for p in paths]
    dates = list(market)
    if [d for d in dates if d >= min(fund)] != list(fund):
        raise ValueError('ETF trading calendars differ')
    prices = [market[d] for d in dates]
    funds = [fund.get(d) for d in dates]
    stem, column, methodology = FACTORS['big_high_momentum']
    archive = history / f'{stem}_CSV.zip'
    mom, details = read_french_monthly(archive, column)
    source = dict(**source_record(archive), **details,
                  download_url=f'{FRENCH}ftp/{archive.name}',
                  methodology_url=f'{FRENCH}Data_Library/{methodology}')
    spy_path = history/'SPY.json'
    spy = month_end_closes(spy_path, 'SPY')
    months = list(range(min(spy), min(max(spy),max(mom))+1))
    balance = [1.0]
    for m in months[1:]:
        balance.append(balance[-1]*(1+mom[m]))
    panels = {}
    for key, labels, base, sleeve, short, long in [
            ('ETF', list(map(str,dates)),prices,funds,21,63),
            ('academic_monthly',list(map(month_label,months)),[spy[m][1] for m in months],balance,1,3)]:
        panels[key] = {str(t): panel(labels,base,sleeve,short,long,t/100) for t in (10,15,20)}
    return dict(sources=[source_record(p) for p in [*paths,spy_path]]+[source],
                etf_first_signal_eligible=str(min(fund)),etf_end=str(END),
                proxy_start=month_label(months[0]),proxy_end=month_label(months[-1]),
                fast_rebound_minimum_period_return=.1, panels=panels)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--etf', required=True,type=Path)
    p.add_argument('--history', required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    args.output.write_text(json.dumps(build(args.etf,args.history),indent=2,allow_nan=False)+'\n')
