"""Check published derived data using the standard library. No market data needed."""
import argparse
import csv
import math
import statistics
from collections import Counter
from datetime import date
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
MINUTES = {
    "sessions": (2, 3), "buys": (3, 5), "quote_check": (2, 4),
    "opens": (10, 15), "exits": (10, 15), "held": (1, 2), "rebalance": (10, 15)
}


def read(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def close(a, b):
    return math.isclose(float(a), float(b), rel_tol=1e-10, abs_tol=1e-6)


def workload(activity, automated):
    values = []
    for bound in (0, 1):
        costs = [sum(int(row[key])*rates[bound] for key, rates in MINUTES.items()
                     if key != "sessions" or not automated) for row in activity]
        values.append((statistics.mean(costs), max(costs)))
    return values


def verify_case(tables, case, expected):
    months = [r for r in tables["activity"] if r["case"] == case]
    trades = [r for r in tables["spreads"] if r["case"] == case]
    plan = next(r for r in tables["funding"] if r["case"] == case and r["mode"] == "monthly")
    def total(key):
        return sum(int(r[key]) for r in months)

    assert len(set(r["month"] for r in months)) == len(months)
    assert (len(months), total("sessions"), total("buys"), total("opens"), total("held")) == expected
    assert total("opens") == total("exits") == len(trades) == int(plan["opens"])
    assert total("held") == sum(int(r["sessions"]) for r in trades)
    assert close(sum(float(r["cost"]) for r in trades), plan["premium"])
    assert close(100000 + len(months)*1000, plan["contributed"])
    for m in months:
        assert int(m["opens"]) <= int(m["quote_check"]) <= int(m["screen"]) <= int(m["weak"]) <= int(m["sessions"])
        for key, field in (("opens","opened"), ("exits","closed")):
            assert int(m[key]) == sum(t[field][:7] == m["month"] for t in trades)
    previous = ""
    for r in trades:
        assert previous < r["opened"] < r["closed"] < r["expiry"]
        previous = r["closed"]
        assert (date.fromisoformat(r["closed"]) - date.fromisoformat(r["opened"])).days == int(r["days"])
        assert 0 < int(r["sessions"]) <= int(r["days"])
        assert int(r["contracts"]) > 0 and float(r["upper"]) > float(r["lower"])
        assert close(float(r["monthly_cash"])+float(r["etf_sales"]), r["cost"])
        assert close(float(r["proceeds"])-float(r["cost"]), r["pnl"])
    print(f"{case}: {len(months)} months, {total('buys')} buy batches, {total('screen')} screen days, "
          f"{total('quote_check')} quote reviews, {len(trades)} entries, {len(trades)*12/len(months):.2f}/year")
    print("Annual entries", dict(Counter(r["opened"][:4] for r in trades)))
    print("Median holding period (calendar days)", statistics.median(int(r["days"]) for r in trades))
    for automated in (False, True):
        (lo, peak_lo), (hi, peak_hi) = workload(months, automated)
        print("With daily screening automated" if automated else "Manual",
              f"{lo:.1f}-{hi:.1f} min/month, {lo/5:.1f}-{hi/5:.1f} h/year, peak {peak_lo}-{peak_hi} min/month")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", type=Path, help="Also compare a fresh replay with every published row")
    args = parser.parse_args()
    tables = {p.stem: read(p) for p in sorted(RESULTS.glob("*.csv"))}
    expected_counts = dict(activity=262, spreads=79, funding=48, sensitivity=44,
                           rolling=90, capital=24, experiments=352)
    for name, count in expected_counts.items():
        assert len(tables[name]) == count, name
    verify_case(tables,"full",(203,4253,422,63,628))
    verify_case(tables,"recent",(59,1232,134,16,170))
    assert len(set(r["name"] for r in tables["experiments"])) == 88
    windows = {(r["start"],r["name"]):r for r in tables["rolling"] if int(r["start"])>=2010}
    for other, expected in (("dca",(7,12)),("prior_whole",(13,8))):
        counts = tuple(sum(float(windows[str(y),"leader"][k]) > float(windows[str(y),other][k])
                           for y in range(2010,2023)) for k in ("annual","draw"))
        assert counts == expected
    for row in tables["funding"]:
        annual = [float(r[row["mode"]]) for r in tables["annual"] if r["case"] == row["case"]]
        assert annual and all(v > -100 for v in annual)
        assert -100 < float(row["draw"]) <= 0
    if args.compare:
        for key, published in tables.items():
            replayed = read(args.compare/(key+".csv"))
            for i,(a,b) in enumerate(zip(published,replayed,strict=True)):
                assert a.keys()==b.keys()
                for field in a:
                    assert a[field] == b[field] or close(a[field],b[field]), (key,i,field)
        print("Replay matches all published tables.")
    print("Derived-table checks passed.")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O so the checks execute.")
    main()
