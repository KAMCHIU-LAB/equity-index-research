"""Quote-aligned replay and read-only opening/closing review.

Uses the frozen strategy's signals with a new execution convention. A missing
quote aborts the affected replay; this module never substitutes modeled prices.
"""
import argparse
import hashlib
import json
from datetime import date, datetime
from tempfile import TemporaryDirectory
from pathlib import Path

import pandas as pd

from engine import metrics
from execution_market import SignalMarket
from execution_quotes import Calendar, CoverageError, Fees, NY, QuoteBook, finite, opening_plan, proportional_sale, strikes

SYMBOLS = ("SPY", "QQQ")
DEFAULT_ANNUAL_BUDGET = .0075


class Account:
    def __init__(self, cash, fees):
        self.cash = cash
        self.fees = fees
        self.units = [0., 0.]  # total-return equivalent units; raw fills as quoted
        self.used = {}

    def holdings(self, factors):
        return tuple(unit*factor for unit, factor in zip(self.units, factors))

    def trade(self, j, quantity, side, quote, factor):
        key = quote.timestamp, j, side
        self.used[key] = self.used.get(key, 0.) + quantity
        quote.require_size(side, self.used[key])
        fee = self.fees.stock(quantity)
        if side == "buy":
            self.cash -= quantity*quote.ask + fee
            self.units[j] += quantity/factor
        else:
            self.cash += quantity*quote.bid - fee
            self.units[j] -= quantity/factor
        if self.cash < -1e-7 or self.units[j] < -1e-8:
            raise CoverageError("Insufficient cash or stock for quoted fill")

    def buy_equal(self, amount, quotes, factors):
        amount = min(self.cash, amount)
        for j, (quote, factor) in enumerate(zip(quotes, factors)):
            n = self.fees.affordable_shares(amount/2, quote.ask)
            if n:
                self.trade(j, n, "buy", quote, factor)

    def sell(self, shares, quotes, factors):
        for j, (n, quote, factor) in enumerate(zip(shares, quotes, factors)):
            if n:
                self.trade(j, n, "sell", quote, factor)

    def values(self, quotes, factors):
        return [n*q.mid for n, q in zip(self.holdings(factors), quotes)]

    def rebalance(self, quotes, factors):
        a, b = self.values(quotes, factors)
        over, under = (0, 1) if a >= b else (1, 0)
        difference = abs(a-b)
        if difference <= 1e-8:
            return
        q_sell, q_buy = quotes[over], quotes[under]
        # Solve equal midpoint values after both quoted sides and fees.
        low, high = 0., difference/q_sell.mid
        for _ in range(60):
            n = (low+high)/2
            proceeds = n*q_sell.bid-self.fees.stock(n)
            bought = self.fees.affordable_shares(proceeds, q_buy.ask)
            if n*q_sell.mid+bought*q_buy.mid >= difference:
                high = n
            else:
                low = n
        proceeds = high*q_sell.bid-self.fees.stock(high)
        bought = self.fees.affordable_shares(proceeds, q_buy.ask)
        if bought:
            self.trade(over, high, "sell", q_sell, factors[over])
            self.trade(under, bought, "buy", q_buy, factors[under])


def get_equity(book, day, phase):
    return tuple(book.get(day, phase, symbol) for symbol in SYMBOLS)


def available_orders(market, start, end, kind):
    orders = market.orders[kind]
    active = orders.loc[orders.date.between(start, end)]
    groups = {d: rows.action.to_list() for d, rows in active.groupby("date")}
    return groups


def planned_fraction(action, dca_remaining):
    if action == "dca":
        return 1/dca_remaining
    return {"first": 1/3, "second": 1/2, "third": 1., "month_end": 1.}[action]


def replay(market, book, calendar, start, end, fees, initial, monthly, hedge, cash_only=False, flows=None,
           annual_budget=DEFAULT_ANNUAL_BUDGET):
    annual_budget = finite(annual_budget, "annual budget fraction")
    if annual_budget > 1:
        raise CoverageError("Annual budget must be a fraction between 0 and 1")
    indices = market.period(start, end)
    if len(indices) < 2:
        raise CoverageError("Replay needs at least two sessions")
    dates = market.index[indices.start:indices.stop]
    days = [d.date() for d in dates]
    expected = [d for d in calendar.days if days[0] <= d <= days[-1]]
    if days != expected or (days[0] != date.fromisoformat(start) or days[-1] != date.fromisoformat(end)):
        raise CoverageError("Market bars and calendar must exactly cover requested session window")
    if calendar.previous(days[0]).month == days[0].month:
        raise CoverageError("Start must be first trading session of a month")
    next_days = [d for d in calendar.days if d > days[-1]]
    if not next_days or next_days[0].month == days[-1].month:
        raise CoverageError("End must be last trading session of a month")
    groups = available_orders(market, dates[0], dates[-1], "timing" if hedge else "dca")
    account = Account(0., fees)
    previous = spent = budget = 0.
    nav = 1.
    armed = True
    position = None
    trades, records = [], []
    dca_remaining = 0
    for i in indices:
        stamp = market.index[i]
        day = stamp.date()
        if i == 0 or calendar.previous(day) != market.index[i-1].date():
            raise CoverageError(f"Missing preceding finalized session for {day}")
        end_quotes = get_equity(book, day, "preclose")
        factors = market.adj[:,i]/market.close[:,i]
        if min(factors) <= 0:
            raise CoverageError("Invalid equity adjustment factor")
        start_month = i == indices.start or market.index[i-1].month != stamp.month
        if start_month:
            dca_remaining = 4
        flow = (initial if i == indices.start else 0.) + (monthly if start_month else 0.)
        if flows is not None:
            flow = (initial if i == indices.start else 0.) + flows.get(day, 0.)
        account.cash += flow
        if i == indices.start or stamp.year != market.index[i-1].year:
            budget = (previous+flow)*annual_budget if hedge else 0.
            spent = 0.
        actions = groups.get(stamp, [])
        lump = initial if i == indices.start else 0.
        if lump or any(a != "month_end" for a in actions):
            open_quotes = get_equity(book, day, "open")
            if lump:
                account.buy_equal(lump, open_quotes, factors)
            for action in actions:
                if action != "month_end":
                    fraction = planned_fraction(action, dca_remaining)
                    account.buy_equal(account.cash*fraction, open_quotes, factors)
                    if action == "dca":
                        dca_remaining -= 1
        if "month_end" in actions:
            account.buy_equal(account.cash, end_quotes, factors)
        if i in market.rebalance:
            account.rebalance(end_quotes, factors)
        mark = 0.
        if hedge:
            prior = i-1
            recover = bool(market.recovered[1,prior])
            if recover:
                armed = True
            if position:
                expiry, upper, lower, quantity, cost = position
                if day >= expiry:
                    raise CoverageError("Open option reached expiry; no synthetic exercise settlement")
                spread = book.spread(day, expiry, upper, lower)
                if recover or calendar.exit_due(day, expiry):
                    proceeds = spread.closing_proceeds(fees.option, quantity)
                    if account.cash+proceeds < 0:
                        shares, _, _ = proportional_sale(-(account.cash+proceeds), account.holdings(factors), end_quotes, fees)
                        account.sell(shares, end_quotes, factors)
                    account.cash += proceeds
                    if proceeds > 0:
                        account.buy_equal(proceeds, end_quotes, factors)
                    trades.append(dict(date=day, action="exit", contracts=quantity, cashflow=proceeds,
                                       pnl=proceeds-cost, upper=upper, lower=lower, expiry=expiry,
                                       reason="recovery" if recover else "expiry_window", budget=budget, spent=spent))
                    position = None
                else:
                    mark = spread.mark*quantity
            eligible = (market.weak[prior] and market.vols[0,prior] <= .30 and market.vols[1,prior] <= .375
                        and armed and position is None and spent < budget-1e-8)
            if eligible:
                # No quote required if even one standard contract breaches the notional cap.
                values = account.values(end_quotes, factors)
                if sum(values)*.5 >= end_quotes[1].mid*100:
                    expiry = calendar.expiry(day)
                    upper, lower = strikes(market.close[1,prior])
                    spread = book.spread(day, expiry, upper, lower)
                    plan = opening_plan(spread, account.cash, account.holdings(factors), end_quotes,
                                        max(0., budget-spent), fees, cash_only)
                    quantity = plan["contracts"]
                    if quantity:
                        account.sell(plan["sell_shares"], end_quotes, factors)
                        account.cash -= plan["cost"]
                        spent += plan["budget_used"]
                        position = expiry, upper, lower, quantity, plan["cost"]
                        mark = spread.mark*quantity
                        armed = False
                        trades.append(dict(date=day, action="open", contracts=quantity, cashflow=-plan["cost"],
                                           pnl=0., upper=upper, lower=lower, expiry=expiry,
                                           reason="joint", budget=budget, spent=spent))
        spy, qqq = account.values(end_quotes, factors)
        value = spy+qqq+account.cash+mark
        if value <= 0 or account.cash < -1e-7 or spent > budget+1e-6:
            raise CoverageError(f"Invalid account state at {day}")
        nav *= value/(previous+flow)
        previous = value
        records.append(dict(date=stamp, nav=nav, value=value, flow=flow, spy=spy, qqq=qqq,
                            cash=account.cash, option=mark, cap=budget, spent=spent))
    frame = pd.DataFrame(records).set_index("date")
    log = pd.DataFrame(trades, columns=["date","action","contracts","cashflow","pnl","upper","lower","expiry","reason","budget","spent"])
    return frame, log


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_flows(path):
    if path is None:
        return None
    rows = pd.read_csv(path)
    if rows.date.duplicated().any():
        raise CoverageError("Duplicate cash flow date")
    return {date.fromisoformat(d):finite(a,"cash flow") for d,a in zip(rows.date,rows.amount)}


def compare(args, book, calendar, fees):
    market = SignalMarket(args.daily, calendar)
    if (date.fromisoformat(args.start) not in calendar.closes
            or date.fromisoformat(args.end) not in calendar.closes):
        raise CoverageError("Replay endpoints must be trading sessions")
    if calendar.previous(date.fromisoformat(args.start)).month == date.fromisoformat(args.start).month:
        raise CoverageError("Start must be first trading session of a month")
    upcoming = [d for d in calendar.days if d > date.fromisoformat(args.end)]
    if not upcoming or upcoming[0].month == date.fromisoformat(args.end).month:
        raise CoverageError("End must be last trading session of a month")
    if (pd.Timestamp(args.start) not in market.index or pd.Timestamp(args.end) not in market.index):
        raise CoverageError("Daily panel must cover both requested endpoints")
    market.prepare_orders(args.start,args.end)
    if not args.synthetic and any("synthetic" in name.lower() for name in [*book.sources,*market.sources.values()]):
        raise CoverageError("Synthetic fixtures require --synthetic")
    flows = get_flows(args.flows)
    if flows is not None and any(pd.Timestamp(d) not in market.index or not args.start <= d.isoformat() <= args.end for d in flows):
        raise CoverageError("Cash flow dates must be trading sessions within the requested window")
    results = {}
    sessions = {}
    for hedge, name in ((False,"dca"),(True,"timing_hedge")):
        frame, log = replay(market, book, calendar, args.start, args.end, fees,
                            finite(args.initial,"initial"), finite(args.monthly,"monthly"), hedge, args.cash_only, flows, args.annual_budget)
        results[name] = metrics(frame, log)
        sessions[name] = (frame, log)
    # Input fingerprint names identify data without publishing private paths.
    report = dict(status="synthetic_fixture" if args.synthetic else "complete_external_snapshot_replay", start=args.start, end=args.end, sources=sorted(book.sources),
                  quotes_sha256=sha(book.path), calendar_sha256=sha(calendar.path),
                  daily_sha256=sha(args.daily), daily_sources=market.sources,
                  history_start=str(market.index[0].date()),
                  flows_sha256=sha(args.flows) if args.flows else None,
                  initial=args.initial, monthly=None if flows is not None else args.monthly,
                  fees=vars(fees), cash_only=args.cash_only, annual_budget_fraction=args.annual_budget, results=results)
    out=Path(args.output)
    if out.exists():
        raise CoverageError("Output directory must be new")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temporary:
        staged=Path(temporary)/"result"
        staged.mkdir()
        for name,(frame,log) in sessions.items():
            frame.to_csv(staged/f"{name}_daily.csv")
            log.to_csv(staged/f"{name}_trades.csv",index=False)
        (staged/"summary.json").write_text(json.dumps(report,indent=2,default=lambda n:n.item())+"\n")
        if out.exists():
            raise CoverageError("Output directory appeared during replay")
        staged.rename(out)
    print(json.dumps(report, indent=2, default=lambda n:n.item()))


def review(args, book, calendar, fees):
    day = date.fromisoformat(args.session)
    previous = calendar.previous(day)
    market = SignalMarket(args.daily,calendar)
    prior = pd.Timestamp(previous)
    if prior not in market.index or market.index.get_loc(prior)<20:
        raise CoverageError("Previous completed session or warmup unavailable")
    i = market.index.get_loc(prior)
    quotes = get_equity(book, day, "preclose")
    recover = bool(market.recovered[1,i])
    eligible = bool(market.weak[i] and market.vols[0,i]<=.30 and market.vols[1,i]<=.375)
    if args.live:
        if any("synthetic" in name.lower() for name in [*book.sources,*market.sources.values()]):
            raise CoverageError("Synthetic input cannot be used for live review")
        snapshot = quotes[1].timestamp
        age = (datetime.now(NY)-snapshot).total_seconds()
        if not 0<=age<=60 or any(q.data_mode!="real_time" for key,q in book.quotes.items() if key[0]==day):
            raise CoverageError("Live review requires real-time snapshot within 60 seconds")
    result = dict(session=str(day), previous=str(previous), timestamp=quotes[1].timestamp.isoformat(),
                  sources=sorted(book.sources), daily_sha256=sha(args.daily), daily_sources=market.sources,
                  joint_weak_and_iv=eligible, recovery=recover, armed_after_signal=(args.state=="flat_armed" or recover),
                  order_routing=False, margin_check_required=True, action="none")
    if args.state == "active":
        if args.expiry is None or args.upper is None or args.lower is None or args.contracts is None or args.contracts < 1:
            raise CoverageError("Active position requires expiry, upper, lower and contracts")
        expiry = date.fromisoformat(args.expiry)
        if day >= expiry:
            raise CoverageError("Expired/expiring position needs broker reconciliation")
        spread = book.spread(day, expiry, args.upper, args.lower)
        if recover or calendar.exit_due(day, expiry):
            result.update(action="close_review", contracts=args.contracts,
                          proceeds=spread.closing_proceeds(fees.option,args.contracts))
    elif eligible and (args.state == "flat_armed" or recover):
        holdings = (args.spy_shares,args.qqq_shares)
        if sum(n*q.mid for n,q in zip(holdings,quotes))*.5 >= quotes[1].mid*100 and args.remaining_budget>0:
            expiry = calendar.expiry(day)
            upper, lower = strikes(market.close[1,i])
            spread = book.spread(day, expiry, upper, lower)
            plan = opening_plan(spread, args.cash, holdings, quotes, args.remaining_budget, fees,args.cash_only)
            result.update(action="open_review" if plan["contracts"] else "none", upper=upper,lower=lower,
                          expiry=str(expiry), **plan)
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", required=True)
    parser.add_argument("--quotes", required=True)
    parser.add_argument("--calendar", required=True)
    parser.add_argument("--option-fee",type=float,required=True)
    parser.add_argument("--stock-fee-per-share",type=float,required=True)
    parser.add_argument("--stock-minimum",type=float,required=True)
    parser.add_argument("--cash-only",action="store_true")
    subs=parser.add_subparsers(dest="command",required=True)
    run=subs.add_parser("compare")
    run.add_argument("--start",required=True)
    run.add_argument("--end",required=True)
    run.add_argument("--initial",type=float,default=100000.)
    run.add_argument("--monthly",type=float,default=1000.)
    run.add_argument("--flows")
    run.add_argument("--annual-budget", type=float, default=DEFAULT_ANNUAL_BUDGET,
                     help="Annual gross budget as a fraction of opening portfolio value, e.g. 0.0075")
    run.add_argument("--output",required=True)
    run.add_argument("--synthetic",action="store_true",help="Label a synthetic fixture explicitly")
    live=subs.add_parser("review")
    live.add_argument("--session",required=True)
    live.add_argument("--live",action="store_true",help="Require a real-time snapshot no older than 60 seconds")
    live.add_argument("--cash",type=float,required=True)
    live.add_argument("--spy-shares",type=float,required=True)
    live.add_argument("--qqq-shares",type=float,required=True)
    live.add_argument("--remaining-budget",type=float,required=True)
    live.add_argument("--state",choices=("flat_armed","flat_used","active"),required=True)
    live.add_argument("--expiry")
    live.add_argument("--upper",type=float)
    live.add_argument("--lower",type=float)
    live.add_argument("--contracts",type=int)
    args=parser.parse_args()
    try:
        fees=Fees(args.option_fee,args.stock_fee_per_share,args.stock_minimum)
        book=QuoteBook(args.quotes)
        calendar=Calendar(args.calendar)
        calendar.check(book)
        if args.command=="compare":
            compare(args,book,calendar,fees)
        else:
            for name in ("cash","spy_shares","qqq_shares","remaining_budget"):
                finite(getattr(args,name),name)
            review(args,book,calendar,fees)
    except (CoverageError, OSError, ValueError, KeyError, IndexError) as exc:
        parser.exit(2,f"INPUT/COVERAGE FAILURE: {exc}\n")


if __name__=="__main__":
    main()
