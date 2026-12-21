"""One daily signal input for quote replay and order review."""
import numpy as np
import pandas as pd

from engine import extreme, monthly_orders, risk_states, schedule
from execution_quotes import CoverageError

SYMBOLS = ("SPY", "QQQ")
BREADTH = ("sp20", "sp50", "sp200", "nd20", "nd50", "nd200")
PRICES = ("SPY_close", "SPY_adj", "QQQ_close", "QQQ_adj", "RSP_close", "RSP_low", "VIX", "VXN")
SOURCES = ("equity_source", "vol_source", "breadth_source")


class SignalMarket:
    def __init__(self, path, calendar):
        self.path = path
        table = pd.read_csv(path, index_col="date", parse_dates=True)
        if not table.index.is_unique or not table.index.is_monotonic_increasing or len(table) < 21:
            raise CoverageError("Daily table needs unique ordered sessions and at least 21 rows")
        if any(c not in table for c in (*PRICES,*BREADTH,*SOURCES)):
            raise CoverageError(f"Daily columns must include {', '.join((*PRICES,*BREADTH,*SOURCES))}")
        if any(table[c].isna().any() or table[c].nunique() != 1 or not str(table[c].iloc[0]).strip() for c in SOURCES):
            raise CoverageError("Use one explicitly identified series per input type for the whole daily panel")
        numeric = table[list(PRICES)].to_numpy(dtype=float)
        if not np.isfinite(numeric).all() or (numeric<=0).any() or (table.RSP_low>table.RSP_close).any():
            raise CoverageError("Invalid daily price or volatility")
        breadth = table[list(BREADTH)].to_numpy(dtype=float)
        if ((breadth<0)|(breadth>100)|np.isinf(breadth)).any():
            raise CoverageError("Breadth outside 0–100")
        self.index = table.index
        if [d.date() for d in table.index] != [d for d in calendar.days if table.index[0].date()<=d<=table.index[-1].date()]:
            raise CoverageError("Daily sessions differ from the exchange calendar")
        self.sources = {c:str(table[c].iloc[0]) for c in SOURCES}
        self.bars = {s:pd.DataFrame({"close":table[f"{s}_close"]}) for s in (*SYMBOLS,"RSP")}
        self.bars["RSP"]["low"] = table.RSP_low
        self.close = table[["SPY_close","QQQ_close"]].to_numpy().T
        self.adj = table[["SPY_adj","QQQ_adj"]].to_numpy().T
        self.vols = table[["VIX","VXN"]].to_numpy().T/100
        states = [risk_states(self.bars[s])["slope"] for s in SYMBOLS]
        self.weak = (states[0][0]&states[1][0]).to_numpy()
        self.recovered = np.stack([s[1] for s in states])
        long=table[["sp50","sp200","nd50","nd200"]]
        short=table[["sp20","sp50","nd20","nd50"]]
        self.fear = extreme(self.bars,long,short,15)
        # A missing breadth family is harmless if another complete condition is already true.
        long_known = long.notna().all(axis=1)&long[["sp50","nd50"]].shift().notna().all(axis=1)
        short_known = short.notna().all(axis=1)&short.shift().notna().all(axis=1)
        self.breadth_known = (long_known&short_known)|self.fear
        self.draw = (self.bars["SPY"].close/self.bars["SPY"].close.cummax()<=.90)&(self.bars["QQQ"].close/self.bars["QQQ"].close.cummax()<=.90)
        self.rebalance=set()
        for yr in self.index.year.unique():
            target=pd.Timestamp(yr,8,1)+pd.offsets.WeekOfMonth(week=2,weekday=4)
            i=self.index.searchsorted(target,side="right")-1
            if i>=0 and self.index[i].month==8 and self.index[i].year==yr:
                self.rebalance.add(i)

    def period(self,start,end):
        return range(self.index.searchsorted(start),self.index.searchsorted(end,side="right"))

    def prepare_orders(self, start, end):
        period=self.period(start,end)
        if period.start<20:
            raise CoverageError("Need at least 20 completed sessions before replay starts")
        dates=self.index[period.start:period.stop]
        if len(dates)==0:
            raise CoverageError("Empty requested window")
        plan=schedule(self.bars["RSP"],dates)
        # If a third-tranche decision could depend on absent breadth values, reject the period.
        for p in plan.values():
            second=p["second"]
            if pd.notna(second):
                candidates=self.draw.loc[second:p["last"]].iloc[:-1]
                for day in candidates[candidates].index:
                    if not self.breadth_known.loc[day]:
                        raise CoverageError(f"Unresolved third-tranche breadth at {day.date()}")
                    if self.fear.loc[day]:
                        break
        self.orders={"timing":monthly_orders(dates,plan,self.fear,"timing"),
                     "dca":monthly_orders(dates,plan,self.fear,"dca4")}
