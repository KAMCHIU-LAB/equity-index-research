"""SPY/QQQ portfolio and European mark approximation. No live trading or data access."""
import json
import math
import os
from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import ndtr

DATA = Path(os.environ.get("HEDGE_INPUTS", "raw/spy-qqq-hedge"))
INITIAL, MONTHLY, FEE = 100_000., 1_000., .0005


def breadth_data(p):
    long = pd.DataFrame(index=p.index)
    short = pd.DataFrame(index=p.index)
    for name, prefix, file in [('SP500','sp','sp500_long.csv'),('NDX','nd','ndx_long.csv')]:
        b = pd.read_csv(DATA/file, index_col='date', parse_dates=True)
        for days in (50,200):
            long[prefix+str(days)] = b[f'above_{days}_day']
        b = pd.DataFrame(json.loads((DATA/f'{name}_breadth.json').read_text())['series'])
        b.date = pd.to_datetime(b.date)
        b = b.set_index('date')
        for days in (20,50):
            short[prefix+str(days)] = b[f'above{days}']
    return long, short


def extreme(p, long, short, threshold=15):
    # Both market indices; declining or flat key breadth, and price drawdown >=10%.
    # 10%, breadth-direction filter and cross-index conjunction are research proxies.
    # Use only available breadth history; missing is not a market buy signal.
    sp, nd = p['SPY'], p['QQQ']
    draw = (sp.close/sp.close.cummax() <= .90) & (nd.close/nd.close.cummax() <= .90)
    long_hit = long.le(threshold).all(axis=1) & long.notna().all(axis=1)
    short_hit = short.le(threshold).all(axis=1) & short.notna().all(axis=1)
    long_not_rising = (long[['sp50','nd50']].diff() <= 0).all(axis=1)
    short_not_rising = (short.diff() <= 0).all(axis=1)
    result = ((long_hit & long_not_rising) | (short_hit & short_not_rising)) & draw
    return result.fillna(False)


def schedule(rsp, index):
    """First and second candidates use full day low; execute next session open."""
    previous = rsp.close.shift()
    month_previous = rsp.groupby(rsp.index.to_period('M')).close.last().shift()
    reference = pd.Series(rsp.index.to_period('M').map(month_previous), index=rsp.index)
    daily = rsp.low <= .99*previous
    monthly = rsp.low <= .95*reference
    info = {}
    for month, group in pd.Series(index, index=index).groupby(index.to_period('M')):
        days = pd.DatetimeIndex(group.index)
        # Third Friday known at start of the month; holidays use prior session.
        third = month.to_timestamp() + pd.offsets.WeekOfMonth(week=2,weekday=4)
        fallback = days[days <= third][-1]
        # Guarantee trade by due date, no execution using future close.
        trigger = days[(daily.reindex(days).fillna(False)) & (days < fallback)]
        first = days[days.get_loc(trigger[0])+1] if len(trigger) else fallback
        first_signal = trigger[0] if len(trigger) else pd.NaT
        # Wait until regular tranche actually executed; monthly signal can then occur.
        hits = days[(monthly.reindex(days).fillna(False)) & (days >= first) & (days < days[-1])]
        second = days[days.get_loc(hits[0])+1] if len(hits) else pd.NaT
        info[month] = {'first':first,'first_signal':first_signal,'second':second,
                       'second_signal':hits[0] if len(hits) else pd.NaT,'last':days[-1]}
    return info


def xirr(index, flows, terminal):
    times=(index-index[0]).days.to_numpy()/365.25
    payments=-np.asarray(flows,dtype=float).copy(); payments[-1]+=terminal
    def npv(r): return np.sum(payments/(1+r)**times)
    try: return brentq(npv,-.95,10)*100
    except ValueError: return np.nan


def monthly_orders(dates, plan, fear, kind):
    """Build the same auction weights for both sleeves before funding the overlay."""
    rows = []
    for month, group in pd.Series(dates, index=dates).groupby(dates.to_period("M")):
        days = pd.DatetimeIndex(group.index)
        if kind == "dca4":
            for offset in (0, 7, 14, 21):
                day = days[days.searchsorted(month.to_timestamp() + pd.Timedelta(days=offset))]
                rows.append((day, "dca", MONTHLY/4))
            continue
        targets = plan[month]
        first, second, last = targets["first"], targets["second"], targets["last"]
        part = MONTHLY/3
        rows.append((first, "first", part))
        remaining = MONTHLY - part
        if pd.notna(second):
            rows.append((second, "second", part))
            remaining -= part
            hits = days[(days >= second) & (days < last) & fear.loc[days].to_numpy()]
            if len(hits):
                rows.append((days[days.get_loc(hits[0])+1], "third", remaining))
                remaining = 0.
        if remaining > 1e-8:
            rows.append((last, "month_end", remaining))
    return pd.DataFrame(rows, columns=["date", "action", "amount"])


SYMBOLS = ("SPY", "QQQ")
DIVIDEND_YIELD = {"SPY": .013, "QQQ": .006}
RATE = .03


@dataclass(frozen=True)
class Hedge:
    signal: str
    coverage: float = .5
    days: int = 30
    long_strike: float = .95
    short_strike: float = .85
    slippage: float = .05
    skew: float = .03
    whole_contracts: bool = False
    cooldown: int = 0
    take_profit: float = 0.
    vol_limit: float = 0.
    no_roll: bool = False
    annual_budget: float = 0.


@dataclass
class Position:
    expiry: pd.Timestamp
    upper: float
    lower: float
    units: float
    entry_cost: float
    opened: pd.Timestamp


def risk_states(price):
    close = price.close
    sma20 = close.rolling(20).mean()
    ema20 = close.ewm(span=20, adjust=False, min_periods=20).mean()
    sma60 = close.rolling(60).mean()
    ema60 = close.ewm(span=60, adjust=False, min_periods=60).mean()
    sma200 = close.rolling(200).mean()
    return {
        "slope": (
            (close < sma20) & (close < ema20) & (sma20.diff() < 0) & (ema20.diff() < 0),
            (close > sma20) & (close > ema20) & (sma20.diff() > 0) & (ema20.diff() > 0),
        ),
        "cross": (
            (sma20 < sma60) & (ema20 < ema60),
            (sma20 > sma60) & (ema20 > ema60),
        ),
        "ma200": (close < .97 * sma200, close > 1.03 * sma200),
    }


def put_price(spot, strike, years, vol, dividend, rate=RATE):
    if years <= 0:
        return max(strike - spot, 0.)
    root = math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate - dividend + vol * vol / 2) * years) / (vol * root)
    d2 = d1 - vol * root
    return float(strike * math.exp(-rate * years) * ndtr(-d2) -
                 spot * math.exp(-dividend * years) * ndtr(-d1))


def spread_legs(symbol, spot, position, day, volatility, hedge, rate=RATE):
    years = max((position.expiry - day).days, 0) / 365.25
    # Index volatility proxies ATM IV, deep downside leg has additional skew.
    upper = put_price(spot, position.upper, years, volatility, DIVIDEND_YIELD[symbol], rate)
    lower = put_price(spot, position.lower, years, volatility + hedge.skew, DIVIDEND_YIELD[symbol], rate)
    # Keep modeled quotes within vertical-spread no-arbitrage bounds.
    lower = min(lower, upper)
    upper = min(upper, lower + (position.upper - position.lower) * math.exp(-rate * years))
    return upper, lower


def expiry_date(day, minimum_days):
    # Synthetic monthly expiry approximation: first Friday at least N calendar days ahead.
    expiry = day + timedelta(days=minimum_days)
    return expiry + timedelta(days=(4 - expiry.weekday()) % 7)


def volatility_history():
    values = {}
    for symbol, ticker in (("SPY", "VIX"), ("QQQ", "VXN")):
        frame = pd.read_csv(DATA / f"{ticker}_History.csv")
        dates = pd.to_datetime(frame.DATE, format="%m/%d/%Y")
        values[symbol] = pd.Series(frame.CLOSE.to_numpy() / 100, index=dates).sort_index()
    return values


def run_portfolio(p, dates, buy_orders, hedge, volatility, states, rates=None):
    shares = dict.fromkeys(SYMBOLS, 0.)
    positions = dict.fromkeys(SYMBOLS)
    risk = dict.fromkeys(SYMBOLS, False)
    locked = dict.fromkeys(SYMBOLS, False)
    last_exit = dict.fromkeys(SYMBOLS, -10000)
    previous_marks = dict.fromkeys(SYMBOLS, 0.)
    cash = 0.
    nav = 1.
    prev_value = 0.
    records, trades = [], []
    annual_limit = yearly_spend = 0.
    augs = {
        days[days <= month.to_timestamp() + pd.offsets.WeekOfMonth(week=2, weekday=4)][-1]
        for month in dates.to_period("M").unique()
        if month.month == 8
        for days in [dates[dates.to_period("M") == month]]
    }
    groups = {key: rows for key, rows in buy_orders.groupby("date")}
    for day_index, day in enumerate(dates):
        rows = {s: p[s].loc[day] for s in SYMBOLS}
        flow = INITIAL + MONTHLY if day_index == 0 else MONTHLY if day.month != dates[day_index-1].month else 0.
        cash += flow
        if day_index == 0 or day.year != dates[day_index-1].year:
            annual_limit = (prev_value + flow) * hedge.annual_budget if hedge else 0.
            yearly_spend = 0.
        fee = 0.
        hedge_pnl = 0.
        premiums = 0.
        if day in groups:
            for order in groups[day].itertuples():
                amount = min(cash, order.amount)
                cash -= amount
                fee += amount * FEE
                column = "adj" if order.action == "month_end" else "aopen"
                for s in SYMBOLS:
                    shares[s] += amount * (1 - FEE) / 2 / rows[s][column]

        if day in augs:
            values = {s: shares[s] * rows[s].adj for s in SYMBOLS}
            total = sum(values.values())
            cost = abs(values["SPY"] - values["QQQ"]) * FEE
            fee += cost
            for s in SYMBOLS:
                shares[s] = (total - cost) / 2 / rows[s].adj

        marks = dict.fromkeys(SYMBOLS, 0.)
        rate = RATE if rates is None else rates.loc[day]
        if hedge is not None:
            for s in SYMBOLS:
                row = rows[s]
                # Known previous close -> execute today's close using today's model price.
                previous = p[s].index[p[s].index.get_loc(day) - 1]
                enter, leave = states[s][hedge.signal]
                if enter.loc[previous]:
                    risk[s] = True
                elif leave.loc[previous]:
                    risk[s] = False
                    locked[s] = False
                vol = volatility[s].loc[day]
                pos = positions[s]
                if pos is not None:
                    long, short = spread_legs(s, row.close, pos, day, vol, hedge, rate)
                    # Profit-taking is based on a known previous-day mark, then executes today.
                    harvest = hedge.take_profit > 0 and previous_marks[s] >= pos.entry_cost * (1 + hedge.take_profit)
                    if not risk[s] or day >= pos.expiry or harvest:
                        # Expiry pays intrinsic; early close crosses the estimated bid-ask spread.
                        expired = day >= pos.expiry
                        slip = 0. if expired else hedge.slippage
                        commission = 0. if expired else 1.30 * pos.units / 100
                        proceeds = (long * (1 - slip) - short * (1 + slip)) * pos.units - commission
                        net = proceeds - abs(proceeds) * FEE
                        shares[s] += net / row.adj
                        fee += commission + abs(proceeds) * FEE
                        hedge_pnl += net - pos.entry_cost
                        trades.append((day, s, "expiry" if expired else "exit", pos.opened, pos.expiry,
                                       pos.upper, pos.lower, pos.units, net, net - pos.entry_cost))
                        positions[s] = None
                        if not expired or hedge.no_roll:
                            last_exit[s] = day_index
                        if risk[s] and (hedge.no_roll or harvest):
                            locked[s] = True
                    else:
                        marks[s] = (long - short) * pos.units
                cheap_enough = hedge.vol_limit <= 0 or volatility[s].loc[previous] <= hedge.vol_limit * (1.25 if s == "QQQ" else 1.)
                if risk[s] and positions[s] is None and not locked[s] and day_index - last_exit[s] >= hedge.cooldown and cheap_enough:
                    units = shares[s] * row.adj / row.close * hedge.coverage
                    if hedge.whole_contracts:
                        units = math.floor(units / 100) * 100
                    if units <= 0:
                        continue
                    expiry = expiry_date(day, hedge.days)
                    if expiry <= p[s].index[-1]:
                        expiry = p[s].index[p[s].index.searchsorted(expiry, side="right") - 1]
                    pos = Position(expiry, row.close * hedge.long_strike,
                                   row.close * hedge.short_strike, units, 0., day)
                    long, short = spread_legs(s, row.close, pos, day, vol, hedge, rate)
                    commission = 1.30 * units / 100
                    premium = (long * (1 + hedge.slippage) - short * (1 - hedge.slippage)) * units + commission
                    # Reallocate only enough of this ETF to pay the premium; no outside cash/margin.
                    cost = premium / (1 - FEE)
                    if hedge.annual_budget > 0 and cost > max(0., annual_limit - yearly_spend):
                        factor = max(0., annual_limit - yearly_spend) / cost if cost > 0 else 0.
                        if hedge.whole_contracts:
                            factor = math.floor(pos.units * factor / 100) * 100 / pos.units
                        pos.units *= factor
                        units = pos.units
                        commission *= factor
                        premium *= factor
                        cost *= factor
                    if premium <= 0 or cost >= shares[s] * row.adj:
                        continue
                    shares[s] -= cost / row.adj
                    fee += commission + cost - premium
                    premiums += cost
                    yearly_spend += cost
                    pos.entry_cost = cost
                    positions[s] = pos
                    marks[s] = (long - short) * units
                    trades.append((day, s, "open", day, pos.expiry, pos.upper, pos.lower, units, -cost, np.nan))
        previous_marks = marks.copy()
        equities = {s: shares[s] * rows[s].adj for s in SYMBOLS}
        option_value = sum(marks.values())
        value = sum(equities.values()) + cash + option_value
        assert cash >= -1e-6 and min(shares.values()) >= 0 and value > 0 and option_value >= -1e-6
        nav *= value / (prev_value + flow)
        prev_value = value
        records.append((day, value, flow, cash, nav, fee, option_value, premiums, hedge_pnl,
                        sum(p is not None for p in positions.values()), equities["SPY"], equities["QQQ"]))
    frame = pd.DataFrame(records, columns=["date", "value", "flow", "cash", "nav", "fee",
                                            "option_value", "premium_spent", "closed_hedge_pnl",
                                            "active_hedges", "SPY_equity", "QQQ_equity"]).set_index("date")
    trades = pd.DataFrame(trades, columns=["date", "symbol", "action", "opened", "expiry", "long_strike",
                                         "short_strike", "units", "cashflow", "realized_pnl"])
    return frame, trades


@dataclass(frozen=True)
class Policy:
    underlying: str = "SPY"
    coverage: float = .50
    cap: float = .01
    funding: str = "reserve"
    reinvest: str = "equal"
    trigger: str = "joint"
    ceiling: float = 25.
    friction: float = .05
    skew: float = .03
    upper: float = .95
    lower: float = .85
    duration: int = 30
    monthly_expiry: bool = False
    cash_yield: bool = False
    premium_per_trade: float = 1.
    execution_lag: int = 1
    integer_strikes: bool = True
    close_before: int = 1
    take_profit: float = 0.


def load_history():
    history = pd.read_csv(DATA / "early_etfs.csv", index_col="date", parse_dates=True)
    bars = {}
    for s in (*SYMBOLS, "RSP"):
        prior = history.filter(regex=f"^{s}_").rename(columns=lambda name: name[len(s)+1:])
        recent = pd.read_csv(DATA / f"{s}_long.csv", index_col="date", parse_dates=True)
        bars[s] = pd.concat([prior, recent[prior.columns]])
    index = bars["SPY"].index
    assert index.is_unique and index.is_monotonic_increasing
    assert all(index.equals(frame.index) and frame.notna().all().all() for frame in bars.values())
    vol = volatility_history()
    old = pd.read_csv(DATA / "VXN_FRED_early.csv", index_col="date", parse_dates=True).VXNCLS / 100
    overlap = old.index.intersection(vol["QQQ"].index)
    assert len(overlap) >= 70 and np.allclose(old.loc[overlap], vol["QQQ"].loc[overlap])
    vol["QQQ"] = vol["QQQ"].combine_first(old)
    for symbol in SYMBOLS:
        vol[symbol] = vol[symbol].reindex(index)
        assert vol[symbol].loc["2004-12":].notna().all()
    rate = pd.read_csv(DATA / "DGS3MO.csv", index_col="observation_date", parse_dates=True).DGS3MO
    rate = rate.reindex(index, method="ffill").ffill().shift() / 100
    long, short = breadth_data(bars["SPY"])
    fear = extreme(bars, long, short, 15)
    states = {s: risk_states(bars[s]) for s in SYMBOLS}
    weak = states["SPY"]["slope"][0] & states["QQQ"]["slope"][0]
    for s in SYMBOLS:
        states[s]["joint"] = (weak, states[s]["slope"][1])
    return bars, vol, rate, states, fear


class Market:
    def __init__(self):
        self.bars, self.vol, self.rate, self.states, fear = load_history()
        self.index = self.bars["SPY"].index
        self.close = np.stack([self.bars[s].close for s in SYMBOLS])
        self.adj = np.stack([self.bars[s].adj for s in SYMBOLS])
        self.open = np.stack([self.bars[s].aopen for s in SYMBOLS])
        self.vols = np.stack([self.vol[s] for s in SYMBOLS])
        self.rates = self.rate.to_numpy()
        self.recovered = np.stack([self.states[s]["slope"][1] for s in SYMBOLS])
        self.weak = self.states["SPY"]["joint"][0].to_numpy()
        self.spot60 = np.stack([self.bars[s].close.rolling(60).mean() for s in SYMBOLS])
        self.under60 = (self.close < self.spot60).all(axis=0)
        dates = self.index[self.index >= "2005-01-01"]
        # Use the historical monthly budget dates without the legacy opening lump sum.
        plan = schedule(self.bars["RSP"], dates)
        self.orders = {}
        for name, kind in [("timing", "timing"), ("dca", "dca4")]:
            trades = monthly_orders(dates, plan, fear, kind)
            assert np.allclose(trades.groupby(trades.date.dt.to_period("M")).amount.sum(), MONTHLY)
            self.orders[name] = trades
        self.rebalance = set()
        for year in range(2005, 2027):
            target = pd.Timestamp(year, 8, 1) + pd.offsets.WeekOfMonth(week=2, weekday=4)
            self.rebalance.add(self.index.searchsorted(target,side="right")-1)
        self.first = self.index.to_period("M").duplicated() == False
        self.year_start = self.index.year.duplicated() == False
        self.auction = {}
        for name, trades in self.orders.items():
            opens = np.zeros(len(self.index))
            closes = np.zeros(len(self.index))
            for trade in trades.itertuples():
                i = self.index.get_loc(trade.date)
                order = closes if trade.action == "month_end" else opens
                order[i] += trade.amount / MONTHLY
            self.auction[name] = opens, closes

    def period(self, start, end):
        return range(self.index.searchsorted(start), self.index.searchsorted(end, side="right"))

    @lru_cache(None)
    def expiry(self, i, days, monthly):
        day = self.index[i]
        if monthly:
            target = day + pd.Timedelta(days=21)
            expiry = pd.offsets.WeekOfMonth(week=2, weekday=4).rollforward(target)
        else:
            expiry = expiry_date(day, days)
        if expiry <= self.index[-1]:
            expiry = self.index[self.index.searchsorted(expiry, side="right")-1]
        return expiry

    @lru_cache(None)
    def price(self, i, leg, expiry, high, low, skew):
        pos = Position(expiry, high, low, 100., 0., self.index[i])
        return spread_legs(SYMBOLS[leg], self.close[leg,i], pos, self.index[i],
                           self.vols[leg,i], Hedge("joint",skew=skew), self.rates[i])

    def legacy(self, start, end, whole):
        dates = self.index[self.period(start,end)]
        source = self.orders["timing"]
        trades = source[source.date.between(dates[0],dates[-1])]
        initial = pd.DataFrame([dict(date=dates[0],action="initial",amount=INITIAL,price=0.)])
        orders = pd.concat([initial, trades],ignore_index=True)
        hedge = Hedge("joint",vol_limit=.25,no_roll=True,annual_budget=.01,whole_contracts=whole)
        frame, log = run_portfolio(self.bars, dates, orders, hedge, self.vol, self.states, self.rate)
        return frame, log


def replay(m, start, end, policy=None, orders="timing", initial=INITIAL, monthly=MONTHLY, detail=False, activity=None):
    """A single cross-hedge of the combined stock portfolio. No margin or external cash top-ups."""
    indices = m.period(start, end)
    opens, closes = m.auction[orders]
    leg = 0 if not policy or policy.underlying == "SPY" else 1
    stocks = [0., 0.]
    cash = reserve = previous = budget = spent = 0.
    nav = 1.
    option = None
    last_mark = 0.
    armed = True
    ledger, log = [], []
    for i in indices:
        day = m.index[i]
        new_year = m.year_start[i] or i == indices.start
        flow = (monthly if m.first[i] else 0.) + (initial if i == indices.start else 0.)
        if policy and policy.cash_yield and i > indices.start:
            reserve *= 1 + m.rates[i] * (day-m.index[i-1]).days/365.25
        if new_year:
            budget = (previous + flow) * policy.cap if policy else 0.
            spent = 0.
        if m.first[i]:
            assert abs(cash) < 1e-6
            available = flow
            if policy and policy.funding in ("reserve", "prefund"):
                # Never replenish gross premium allowance from realised hedge gains.
                target = max(0., budget - spent)
                add = min(available, target - reserve)
                reserve += add
                available -= add
            lump = min(initial, available) if i == indices.start else 0.
            monthly_cash = max(0., available-lump)
            cash = monthly_cash
        else:
            lump = 0.
        buy_open = monthly_cash*opens[i]
        buy_close = monthly_cash*closes[i]
        cash -= buy_open + buy_close
        for j in (0,1):
            stocks[j] += (lump+buy_open)*(1-FEE)/2/m.open[j,i] + buy_close*(1-FEE)/2/m.adj[j,i]
        values = [stocks[j]*m.adj[j,i] for j in (0,1)]
        if new_year and policy and policy.funding == "prefund" and budget > reserve:
            factor = 1-(budget-reserve)/(1-FEE)/sum(values)
            stocks = [units*factor for units in stocks]
            values = [value*factor for value in values]
            reserve = budget
        if i in m.rebalance:
            per_stock = (sum(values) - abs(values[0]-values[1])*FEE)/2
            values = [per_stock,per_stock]
            stocks = [per_stock/m.adj[j,i] for j in (0,1)]
        mark = 0.
        if policy:
            prior = i - policy.execution_lag
            recover = m.recovered[leg,prior]
            if recover:
                armed = True
            if option is not None:
                expiry, high, low, quantity, debit = option
                put, sold = m.price(i,leg,expiry,high,low,policy.skew)
                mark = (put-sold)*quantity*100
                exit_due = i + policy.close_before < len(m.index) and m.index[i+policy.close_before]>=expiry
                harvest = policy.take_profit > 0 and last_mark >= policy.take_profit*debit
                if recover or exit_due or day>=expiry or harvest:
                    if day>=expiry:
                        proceeds = mark
                    else:
                        proceeds = ((put-sold-policy.friction*(put+sold))*100-1.30)*quantity
                    # Pay any residual closing charges from cash first, then stocks at cost.
                    proceeds_to_invest = proceeds
                    if proceeds < 0:
                        payment = min(-proceeds,reserve)
                        reserve -= payment
                        proceeds_to_invest += payment
                    if proceeds_to_invest <= 0:
                        to_spy = proceeds_to_invest/2
                    elif policy.reinvest == "SPY":
                        to_spy = proceeds_to_invest
                    elif policy.reinvest == "balance":
                        to_spy = min(proceeds,max(0., (values[1]+proceeds-values[0])/2))
                    else:
                        to_spy = proceeds/2
                    for j,amount in enumerate((to_spy,proceeds_to_invest-to_spy)):
                        stocks[j] += (amount*(1-FEE) if amount>0 else amount/(1-FEE))/m.adj[j,i]
                    log.append((day,"exit",quantity,proceeds,proceeds-debit,high,low,expiry,
                                "recovery" if recover else "profit" if harvest else "expiry_window",budget,spent,0.,0.))
                    mark = 0.
                    option = None
            eligible = m.weak[prior] and armed and option is None and spent < budget-1e-8
            if eligible and policy.trigger == "fresh":
                eligible = not m.weak[prior-1]
            if eligible and policy.trigger == "support":
                eligible = m.under60[prior]
            if eligible and policy.trigger == "confirm":
                eligible = m.weak[prior-1]
            if eligible and policy.trigger == "unconfirmed":
                eligible = not m.under60[prior]
            if eligible:
                # Both IV limits are simultaneous. Each order uses the known signal-day strike grid.
                eligible = m.vols[0,prior] <= policy.ceiling/100 and m.vols[1,prior] <= policy.ceiling*1.25/100
            if activity is not None:
                activity.append(dict(date=day, open_buy=buy_open, close_buy=buy_close,
                    rebalance=int(i in m.rebalance), weak=int(m.weak[prior]),
                    screen=int(m.weak[prior] and m.vols[0,prior] <= policy.ceiling/100
                               and m.vols[1,prior] <= policy.ceiling*1.25/100),
                    quote_check=int(eligible)))
            if eligible:
                underlying = m.close[leg,prior]
                high, low = underlying*policy.upper, underlying*policy.lower
                if policy.integer_strikes:
                    high, low = math.floor(high+.5), math.floor(low+.5)
                expiry = m.expiry(i,policy.duration,policy.monthly_expiry)
                put,sold = m.price(i,leg,expiry,high,low,policy.skew)
                premium = (put-sold+policy.friction*(put+sold))*100+1.30
                allowance = min(budget-spent,budget*policy.premium_per_trade)
                if policy.funding in ("reserve","prefund"):
                    allowance = min(allowance,reserve)
                elif policy.funding=="monthly":
                    # The portion beyond uninvested monthly cash requires an ETF sale.
                    allowance -= max(0.,allowance-cash)*FEE
                else:
                    premium /= (1-FEE)
                notional = 100*m.close[leg,i]
                quantity = min(math.floor(allowance/premium),
                               math.floor(sum(values)*policy.coverage/notional))
                if quantity > 0:
                    debit = quantity*premium
                    from_cash = 0.
                    if policy.funding in ("reserve","prefund"):
                        reserve -= debit
                        from_cash = debit
                    elif policy.funding=="monthly":
                        from_cash = min(debit,max(0.,cash))
                        if from_cash:
                            monthly_cash *= (cash-from_cash)/cash
                            cash -= from_cash
                        sale = (debit-from_cash)/(1-FEE)
                        stocks = [units*(1-sale/sum(values)) for units in stocks]
                        debit = from_cash + sale
                    else:
                        # Both sleeves finance the premium in proportion to market value.
                        factor = 1-debit/sum(values)
                        stocks = [units*factor for units in stocks]
                    spent += debit
                    option = expiry, high, low, quantity, debit
                    mark = (put-sold)*100*quantity
                    armed = False
                    log.append((day,"open",quantity,-debit,0.,high,low,expiry,
                                policy.underlying,budget,spent,from_cash,debit-from_cash))
        last_mark = mark
        spy,qqq = stocks[0]*m.adj[0,i],stocks[1]*m.adj[1,i]
        value = spy+qqq+cash+reserve+mark
        assert min(spy,qqq,cash,reserve,mark) >= -1e-6 and spent <= budget+1e-6
        nav *= value/(previous+flow)
        previous = value
        ledger.append((day,nav,value,flow,spy,qqq,reserve,cash,mark,budget,spent))
    frame = pd.DataFrame(ledger,columns=["date","nav","value","flow","spy","qqq","reserve","cash",
                                         "option","cap","spent"]).set_index("date")
    trades = pd.DataFrame(log,columns=["date","action","contracts","cashflow","pnl","upper","lower",
                                       "expiry","reason","cap","spent","from_cash","sold_etfs"])
    assert np.isclose(frame.flow.sum(),initial+monthly*len(frame.index.to_period("M").unique()))
    if detail:
        assert np.allclose(frame.value,frame[["spy","qqq","reserve","cash","option"]].sum(axis=1))
        assert np.allclose(frame.nav,(frame.value/(frame.value.shift(fill_value=0.)+frame.flow)).cumprod())
    return frame,trades


def metrics(frame, log):
    nav = frame.nav
    elapsed = (nav.index[-1]-nav.index[0]).days/365.25
    draw = nav/nav.cummax()-1
    return dict(annual=100*(nav.iloc[-1]**(1/elapsed)-1),draw=100*draw.min(),
                end=frame.value.iloc[-1],contributed=frame.flow.sum(),
                opens=(log.action=="open").sum(),premium=-log.loc[log.action=="open","cashflow"].sum(),
                volatility=nav.pct_change().std()*100*math.sqrt(252))


PERIODS = {"full":("2010-01-01","2026-11-30"), "recent":("2022-01-01","2026-11-30"),
           "first":("2010-01-01","2016-12-31"), "second":("2017-01-01","2021-12-31"),
           "stress":("2005-01-01","2009-12-31")}
