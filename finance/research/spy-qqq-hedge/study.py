"""Run the frozen experiments from raw files without writing to the published tables."""
import argparse
import hashlib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd

from engine import DATA, Market, PERIODS, Policy, metrics, replay, xirr

ROOT = Path(__file__).resolve().parent
FINAL = Policy("QQQ", ceiling=30, duration=21, funding="monthly", cap=.0075)


def candidates():
    for symbol in ("SPY","QQQ"):
        for trigger in ("joint","fresh","confirm","support"):
            for ceiling in (25,30):
                for funding in ("reserve","sell"):
                    name = f"{symbol}_{trigger}_{ceiling}_{funding}"
                    yield name, Policy(symbol,trigger=trigger,ceiling=ceiling,funding=funding)


def extensions():
    # Anchor 1: joint weakness at VIX 30. Anchor 2: two days confirmation at 25.
    for symbol in ("SPY","QQQ"):
        for trigger,ceiling in (("joint",30),("confirm",25)):
            for funding in ("reserve","sell"):
                anchor = Policy(symbol,trigger=trigger,ceiling=ceiling,funding=funding)
                for variant,override in [
                    ("near", dict(upper=.97,lower=.90)),
                    ("tail", dict(upper=.90,lower=.80)),
                    ("split", dict(premium_per_trade=.5)),
                    ("harvest",dict(take_profit=3.)),
                    ("monthly",dict(monthly_expiry=True)),
                    ("shorter",dict(duration=21)),
                    ("longer",dict(duration=45))]:
                    yield f"{symbol}_{trigger}_{ceiling}_{funding}_{variant}",replace(anchor,**override)


def alternate_rules(p):
    return {
        "leader":p,
        "reserve":replace(p,funding="reserve"),
        "reserve_yield":replace(p,funding="reserve",cash_yield=True),
        "spy_only":replace(p,reinvest="SPY"),
        "underweight":replace(p,reinvest="balance"),
        "lag_2":replace(p,execution_lag=2),
        "slip_10":replace(p,friction=.10),
        "flat_iv":replace(p,skew=0),
        "skew_6":replace(p,skew=.06),
        "monthly_expiry":replace(p,monthly_expiry=True),
        "cap_050":replace(p,cap=.005),
        "cap_075":replace(p,cap=.0075),
        "cap_100":replace(p,cap=.01),
        "cap_125":replace(p,cap=.0125),
        "cover_40":replace(p,coverage=.40),
        "cover_60":replace(p,coverage=.60),
        "ceiling_25":replace(p,ceiling=25),
        "ceiling_35":replace(p,ceiling=35),
        "one_week_less":replace(p,duration=14),
        "one_week_more":replace(p,duration=28),
        "close_3":replace(p,close_before=3),
        "no_timing":p,
    }

def verify(market,frame,ledger,p):
    assert ledger.action.to_list()==["open","exit"]*(len(ledger)//2)+["open"]*(len(ledger)%2)
    assert ledger.contracts.gt(0).all()
    assert np.equal(ledger.contracts%1,0).all()
    for t in ledger.query("action=='open'").itertuples():
        i=market.index.get_loc(t.date)
        assert market.weak[i-p.execution_lag]
        assert market.vols[0,i-p.execution_lag]*100<=p.ceiling+1e-6
        assert market.vols[1,i-p.execution_lag]*100<=p.ceiling*1.25+1e-6
        row=frame.loc[t.date]
        assert np.isclose(-t.cashflow,t.from_cash+t.sold_etfs)
        assert t.contracts*market.close[1,i]*100<=p.coverage*(row.spy+row.qqq+t.sold_etfs)+1e-5
        assert t.upper>t.lower and t.date<t.expiry
    for yr,sub in ledger[ledger.action=="open"].groupby(ledger[ledger.action=="open"].date.dt.year):
        assert -sub.cashflow.sum()<=sub.cap.iloc[0]+1e-6
        assert np.isclose(sub.spent.iloc[-1],-sub.cashflow.sum())
    for a,b in zip(ledger.iloc[::2].itertuples(),ledger.iloc[1::2].itertuples()):
        assert a.contracts==b.contracts and a.date<b.date<a.expiry
        assert np.isclose(a.cashflow+b.cashflow,b.pnl)

def performance(frame,log):
    return dict(**metrics(frame,log),net_cash_with_mark=log.cashflow.sum()+frame.option.iloc[-1],
                active_days=(frame.option>0).sum(),exits=(log.action=="exit").sum(),
                wins=(log.pnl>0).sum(),negative_closes=(log.query('action=="exit"').cashflow<0).sum())

def annual(frame):
    end=frame.nav.groupby(frame.index.year).last()
    return (end/end.shift(fill_value=1)-1)*100


def activity_tables(market, case, activity, trades):
    """One quote review per eligible day, one batch per nonzero buy auction."""
    events = pd.DataFrame(activity).set_index("date")
    events["buys"] = (events.open_buy > 1e-6).astype(int) + (events.close_buy > 1e-6).astype(int)
    events["buy_days"] = (events.buys > 0).astype(int)
    events["sessions"] = 1
    events["opens"] = 0
    events["exits"] = 0
    events["held"] = 0
    pairs = []
    for a, b in zip(trades.iloc[::2].itertuples(), trades.iloc[1::2].itertuples(), strict=True):
        left, right = events.index.get_loc(a.date), events.index.get_loc(b.date)
        assert events.at[a.date, "quote_check"] == 1
        events.loc[events.index[left:right], "held"] = 1
        events.at[a.date, "opens"] = 1
        events.at[b.date, "exits"] = 1
        pairs.append(dict(case=case, opened=a.date, closed=b.date, expiry=a.expiry,
                          sessions=right-left, days=(b.date-a.date).days, reason=b.reason,
                          contracts=a.contracts, upper=a.upper, lower=a.lower, cost=-a.cashflow,
                          monthly_cash=a.from_cash, etf_sales=a.sold_etfs, proceeds=b.cashflow, pnl=b.pnl))
    events["action_days"] = (events[["opens","exits","buys","rebalance"]].sum(axis=1)>0).astype(int)
    counts = events.drop(columns=["open_buy","close_buy"]).groupby(events.index.strftime("%Y-%m")).sum()
    counts.index.name = "month"
    return counts.reset_index().assign(case=case), pd.DataFrame(pairs)


def write(table, out, name):
    table.to_csv(out / (name + ".csv"), index=False, float_format="%.9f")


def simulate(m, out):
    months, pairs, rows, yearly = [], [], [], []
    cases = {**PERIODS, "extended": ("2005-01-01","2026-11-30")}
    for case, period in cases.items():
        returns = {}
        for mode in ("monthly","sell","reserve","prefund","unhedged","dca","prior_whole","prior_model"):
            activity = [] if mode == "monthly" and case in ("full","recent") else None
            if mode.startswith("prior_"):
                frame, trades = m.legacy(*period, mode=="prior_whole")
            else:
                policy = None if mode in ("unhedged","dca") else replace(FINAL,funding=mode)
                frame, trades = replay(m,*period,policy,orders="dca" if mode=="dca" else "timing",
                                       detail=True,activity=activity)
                if policy:
                    verify(m,frame,trades,policy)
            if activity:
                counts, completed = activity_tables(m,case,activity,trades)
                months.append(counts)
                pairs.append(completed)
            returns[mode] = annual(frame)
            rows.append(dict(case=case,mode=mode,**metrics(frame,trades),
                             xirr=xirr(frame.index,frame.flow,frame.value.iloc[-1])))
        yearly.append(pd.DataFrame(returns).rename_axis("year").reset_index().assign(case=case))
    write(pd.concat(months),out,"activity")
    write(pd.concat(pairs),out,"spreads")
    write(pd.concat(yearly),out,"annual")
    write(pd.DataFrame(rows),out,"funding")
    print("Portfolio and activity tables complete",flush=True)


def experiments(m, out):
    rows = []
    for group, variants in (("signals",candidates()),("extensions",extensions())):
        for name,policy in variants:
            for case in ("full","recent","first","second"):
                f,t = replay(m,*PERIODS[case],policy,detail=True)
                rows.append(dict(group=group,name=name,case=case,**metrics(f,t)))
    write(pd.DataFrame(rows),out,"experiments")
    checks = []
    for case in ("full","recent"):
        for name,p in alternate_rules(FINAL).items():
            f,t = replay(m,*PERIODS[case],p,orders="dca" if name=="no_timing" else "timing",detail=True)
            verify(m,f,t,p)
            checks.append(dict(case=case,name=name,**performance(f,t)))
    write(pd.DataFrame(checks),out,"sensitivity")
    sizes = []
    for amount in (50000,100000,150000,200000,500000,1000000):
        for name,p in (("leader",FINAL),("unhedged",None),("dca",None),("reserve",replace(FINAL,funding="reserve"))):
            f,t = replay(m,*PERIODS["recent"],p,initial=amount,orders="dca" if name=="dca" else "timing",detail=True)
            sizes.append(dict(initial=amount,name=name,**metrics(f,t)))
    write(pd.DataFrame(sizes),out,"capital")
    starts = []
    for y in range(2005,2023):
        period = (f"{y}-01-01",min("2026-11-30",f"{y+4}-12-31"))
        for name in ("leader","dca","prior_whole","prior_model","reserve"):
            if name.startswith("prior_"):
                f,t = m.legacy(*period,name=="prior_whole")
            else:
                p = {"leader":FINAL,"dca":None,"reserve":replace(FINAL,funding="reserve")}[name]
                f,t = replay(m,*period,p,orders="dca" if name=="dca" else "timing",detail=True)
            starts.append(dict(start=y,end_date=period[1],name=name,**metrics(f,t)))
    write(pd.DataFrame(starts),out,"rolling")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allow-revisions", action="store_true", help="Accept different input hashes")
    args = parser.parse_args()
    if args.output.resolve() == (ROOT/"results").resolve():
        parser.error("Use a separate output directory for replay")
    for line in (ROOT/"inputs.sha256").read_text().splitlines():
        digest,name = line.split()
        path = DATA/name
        if not path.is_file():
            parser.error(f"Missing {path}. See the data schema in README.en.md.")
        if digest != hashlib.sha256(path.read_bytes()).hexdigest():
            if not args.allow_revisions:
                parser.error(f"Snapshot mismatch for {name}")
            print(f"Revised input: {name}")
    args.output.mkdir(exist_ok=True, parents=True)
    m = Market()
    simulate(m,args.output)
    experiments(m,args.output)
    print(f"Results in {args.output}")


if __name__ == "__main__":
    main()
