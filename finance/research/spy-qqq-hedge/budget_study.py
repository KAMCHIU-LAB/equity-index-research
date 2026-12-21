"""Model-priced annual hedge budget sensitivity on the original frozen inputs."""
import argparse
import hashlib
from dataclasses import replace
from pathlib import Path

import pandas as pd

from engine import DATA, Market, PERIODS, metrics, replay
from study import FINAL, ROOT, annual, verify

CAPS = (0, .0025, .005, .0075, .01, .0125, .015, .02, .03)


def run(out):
    for line in (ROOT / "inputs.sha256").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((DATA / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Snapshot mismatch: {name}")
    market = Market()
    cases = {**PERIODS, "extended": ("2005-01-01", "2026-11-30")}
    rows, years = [], []
    def evaluate(case, period, initial, friction, cap):
        policy = replace(FINAL, cap=cap, friction=friction) if cap else None
        frame, trades = replay(market, *period, policy, initial=initial, detail=True)
        if policy:
            verify(market, frame, trades, policy)
        row = dict(case=case, start=period[0], end_date=period[1], initial=initial,
                   friction=friction, cap=cap, **metrics(frame, trades))
        row["spent_per_year_pct"] = (100*frame.spent.groupby(frame.index.year).max()
                                      / frame.cap.groupby(frame.index.year).max()*cap).mean() if cap else 0.
        rows.append(row)
        if case == "full" and initial == 100000 and friction == .05:
            years.extend(dict(year=year, cap=cap, annual_return=ret)
                         for year, ret in annual(frame).items())
    for case, period in cases.items():
        for friction in (.05, .10):
            for cap in CAPS:
                evaluate(case, period, 100000, friction, cap)
    for start in range(2005, 2023):
        period = (f"{start}-01-01", min("2026-11-30", f"{start+4}-12-31"))
        for cap in CAPS:
            evaluate("rolling", period, 100000, .05, cap)
    for initial in (50000, 200000, 500000):
        for cap in CAPS:
            evaluate("recent", PERIODS["recent"], initial, .05, cap)
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out/"budget_sensitivity.csv", index=False, float_format="%.9f")
    pd.DataFrame(years).to_csv(out/"budget_annual_returns.csv", index=False, float_format="%.9f")
    print(f"{len(rows)} model-priced experiments written to {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    run(args.output)
