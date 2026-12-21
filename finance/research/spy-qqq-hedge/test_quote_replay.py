"""Synthetic contract tests; fixtures are deliberately not market observations."""
import csv
from datetime import date, datetime, time, timedelta
from pathlib import Path
import tempfile
import unittest
import subprocess
import sys
import json

import pandas as pd

from execution_market import SignalMarket
from execution_quotes import Calendar, CoverageError, FIELDS, Fees, NY, QuoteBook, opening_plan, strikes
from quote_replay import replay, get_equity


class QuoteReplayTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.daily, self.quotes, self.calendar = [root/name for name in ("daily.csv","quotes.csv","calendar.csv")]
        all_days = pd.bdate_range("2025-01-01","2025-05-01")
        rows=[]
        for stamp in all_days:
            day=stamp.date()
            n=len(rows)
            price = 500.-max(0,n-30)*2 if day<date(2025,3,5) else 475.+(n-45)*3
            rows.append(dict(date=day, SPY_close=price, SPY_adj=price, QQQ_close=price, QQQ_adj=price,
                             RSP_close=100.,RSP_low=99.5,VIX=20.,VXN=25.,sp20=40.,sp50=40.,sp200=40.,
                             nd20=40.,nd50=40.,nd200=40.,equity_source="SYNTHETIC",vol_source="SYNTHETIC",breadth_source="SYNTHETIC"))
        pd.DataFrame(rows).to_csv(self.daily,index=False)
        pd.DataFrame(dict(session=all_days.date,session_close="16:00")).to_csv(self.calendar,index=False)
        self.cal=Calendar(self.calendar)
        self.market=SignalMarket(self.daily,self.cal)
        self.start,self.end="2025-03-03","2025-03-31"
        self.market.prepare_orders(self.start,self.end)
        first=date.fromisoformat(self.start)
        prior=self.cal.previous(first)
        self.upper,self.lower=strikes(self.market.close[1,self.market.index.get_loc(pd.Timestamp(prior))])
        self.expiry=self.cal.expiry(first)
        self.rows=[]
        for row in rows:
            day=row["date"]
            if not first<=day<=date.fromisoformat(self.end):
                continue
            for phase in ("open","preclose"):
                for symbol in ("SPY","QQQ"):
                    self.rows.append(self.row(day,phase,symbol,"STK","","",1,row[f"{symbol}_close"]-.01,row[f"{symbol}_close"]+.01,10000))
            if day < self.expiry:
                self.rows.append(self.row(day,"preclose","QQQ","P",self.expiry,self.upper,100,4.90,5.10,10))
                self.rows.append(self.row(day,"preclose","QQQ","P",self.expiry,self.lower,100,.90,1.10,10))
        self.write()
        self.fees=Fees(.65,.005,1.)

    def row(self,day,phase,symbol,right,expiry,strike,multiplier,bid,ask,size):
        stamp=datetime.combine(day,time(9,30) if phase=="open" else time(15,55),NY)
        return dict(session=day,phase=phase,timestamp=stamp.isoformat(),session_close="16:00",symbol=symbol,
                    expiry=expiry,right=right,strike=strike,multiplier=multiplier,bid=bid,ask=ask,
                    bid_size=size,ask_size=size,source="SYNTHETIC",root=symbol,currency="USD",
                    deliverable=f"{multiplier} {symbol}",feed="SIP" if right=="STK" else "OPRA",data_mode="historical")

    def write(self):
        with self.quotes.open("w",newline="") as handle:
            writer=csv.DictWriter(handle,fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(self.rows)

    def run_hedge(self):
        return replay(self.market, QuoteBook(self.quotes), self.cal,self.start,self.end,self.fees,300000.,1000.,True)

    def test_prices_and_integer_cap(self):
        book=QuoteBook(self.quotes)
        day=date.fromisoformat(self.start)
        spread=book.spread(day,self.expiry,self.upper,self.lower)
        self.assertAlmostEqual(spread.opening_cost(.65),421.30)
        self.assertAlmostEqual(spread.closing_proceeds(.65,1),378.70)
        self.assertAlmostEqual(spread.mark,400.)
        quotes=get_equity(book,day,"preclose")
        plan=opening_plan(spread,1000.,(300.,300.),quotes,2257.50,self.fees)
        self.assertEqual(plan["contracts"],3)
        self.assertGreater(sum(plan["sell_shares"]),0)
        self.assertLessEqual(plan["budget_used"],2257.50)
        self.assertEqual(opening_plan(spread,1000.,(300.,300.),quotes,2257.50,self.fees,True)["contracts"],2)

    def test_replay_shared_quote_and_exit(self):
        frame, log=self.run_hedge()
        self.assertEqual(log.action.tolist(),["open","exit"])
        self.assertEqual(log.iloc[0].date,date.fromisoformat(self.start))
        self.assertAlmostEqual(-log.iloc[0].cashflow,421.30*log.iloc[0].contracts)
        self.assertAlmostEqual(log.iloc[1].cashflow,378.70*log.iloc[0].contracts)
        self.assertTrue((frame.spent<=frame.cap+1e-8).all())
        self.assertAlmostEqual(frame.flow.sum(),301000.)
        dca,_=replay(self.market,QuoteBook(self.quotes),self.cal,self.start,self.end,self.fees,300000.,1000.,False)
        self.assertEqual(frame.flow.tolist(),dca.flow.tolist())

    def test_annual_budget_parameter(self):
        book=QuoteBook(self.quotes)
        a,_=replay(self.market,book,self.cal,self.start,self.end,self.fees,300000.,1000.,True,annual_budget=.01)
        self.assertAlmostEqual(a.cap.iloc[0],3010.)
        b,log=replay(self.market,book,self.cal,self.start,self.end,self.fees,300000.,1000.,True,annual_budget=0)
        self.assertEqual(b.cap.max(),0.)
        self.assertTrue(log.empty)
        with self.assertRaises(CoverageError):
            replay(self.market,book,self.cal,self.start,self.end,self.fees,300000.,1000.,True,annual_budget=1.01)

    def test_missing_leg_fails_replay(self):
        self.rows=[r for r in self.rows if not (r["session"]==date.fromisoformat(self.start) and r["right"]=="P" and r["strike"]==self.upper)]
        self.write()
        with self.assertRaisesRegex(CoverageError,"Missing exact quote"):
            self.run_hedge()

    def test_missing_held_quote_fails_replay(self):
        self.rows=[r for r in self.rows if not (r["session"]==date(2025,3,4) and r["right"]=="P" and r["strike"]==self.upper)]
        self.write()
        with self.assertRaisesRegex(CoverageError,"Missing exact quote"):
            self.run_hedge()

    def test_stale_or_invalid_quotes(self):
        self.rows[0]["timestamp"]=(datetime.fromisoformat(self.rows[0]["timestamp"])-timedelta(minutes=1)).isoformat()
        self.write()
        with self.assertRaisesRegex(CoverageError,"Wrong snapshot"):
            QuoteBook(self.quotes)

    def test_duplicate_quote(self):
        self.rows.append(self.rows[0])
        self.write()
        with self.assertRaisesRegex(CoverageError,"Duplicate quote"):
            QuoteBook(self.quotes)

    def test_insufficient_size(self):
        for r in self.rows:
            if r["phase"]=="open" and r["right"]=="STK":
                r["ask_size"]=1
        self.write()
        with self.assertRaisesRegex(CoverageError,"Insufficient buy quote"):
            self.run_hedge()

    def cli(self, *args):
        script=Path(__file__).with_name("quote_replay.py")
        return subprocess.run([sys.executable,str(script),"--daily",str(self.daily),"--quotes",str(self.quotes),
                               "--calendar",str(self.calendar),"--option-fee",".65","--stock-fee-per-share",".005",
                               "--stock-minimum","1",*args],capture_output=True,text=True)

    def test_cli_review_matches_replay_and_comparison(self):
        day=date.fromisoformat(self.start)
        book=QuoteBook(self.quotes)
        quotes=get_equity(book,day,"open")
        shares=[self.fees.affordable_shares(150000.,q.ask) for q in quotes]
        cash=301000.-sum(n*q.ask+self.fees.stock(n) for n,q in zip(shares,quotes))
        preview=self.cli("review","--session",self.start,"--cash",str(cash),"--spy-shares",str(shares[0]),
                         "--qqq-shares",str(shares[1]),"--remaining-budget","2257.5","--state","flat_armed")
        self.assertEqual(preview.returncode,0,preview.stderr)
        result=json.loads(preview.stdout)
        self.assertEqual(result["action"],"open_review")
        _,log=self.run_hedge()
        self.assertEqual(log.iloc[0].contracts,result["contracts"])
        self.assertAlmostEqual(-log.iloc[0].cashflow,result["cost"])
        output=str(Path(self.tmp.name)/"result")
        compared=self.cli("compare","--start",self.start,"--end",self.end,"--initial","300000","--synthetic","--output",output)
        self.assertEqual(compared.returncode,0,compared.stderr)
        summary=json.loads((Path(output)/"summary.json").read_text())
        self.assertEqual(summary["status"],"synthetic_fixture")
        self.assertEqual(summary["results"]["timing_hedge"]["opens"],1)
        self.assertEqual(summary["results"]["dca"]["contributed"],summary["results"]["timing_hedge"]["contributed"])

    def test_cli_missing_quote_has_no_results(self):
        self.rows=[r for r in self.rows if r["right"]!="P"]
        self.write()
        output=Path(self.tmp.name)/"failed"
        failed=self.cli("compare","--start",self.start,"--end",self.end,"--initial","300000","--synthetic","--output",str(output))
        self.assertEqual(failed.returncode,2,failed.stderr)
        self.assertIn("Missing exact quote",failed.stderr)
        self.assertFalse(output.exists())

    def test_live_review_rejects_synthetic_sources(self):
        preview=self.cli("review","--live","--session",self.start,"--cash","1000",
                         "--spy-shares","150","--qqq-shares","150","--remaining-budget","1100","--state","flat_armed")
        self.assertEqual(preview.returncode,2,preview.stderr)
        self.assertIn("Synthetic input",preview.stderr)

    def test_partial_month_rejected_before_scheduling(self):
        output=Path(self.tmp.name)/"partial"
        failed=self.cli("compare","--start","2025-03-24","--end",self.end,"--synthetic","--output",str(output))
        self.assertEqual(failed.returncode,2,failed.stderr)
        self.assertIn("first trading session",failed.stderr)
        self.assertFalse(output.exists())

    def test_delayed_or_nonstandard_contract_rejected(self):
        option=next(r for r in self.rows if r["right"]=="P")
        option["data_mode"]="delayed"
        self.write()
        with self.assertRaisesRegex(CoverageError,"Delayed"):
            QuoteBook(self.quotes)
        option["data_mode"]="historical"
        option["deliverable"]="150 QQQ plus cash"
        self.write()
        with self.assertRaisesRegex(CoverageError,"Only standard"):
            QuoteBook(self.quotes)

    def test_calendar_early_close_and_expiry_holiday(self):
        data=pd.read_csv(self.calendar)
        data=data[data.session!="2025-03-28"]
        data.loc[data.session=="2025-03-27","session_close"]="13:00"
        data.to_csv(self.calendar,index=False)
        calendar=Calendar(self.calendar)
        self.assertEqual(calendar.expiry(date(2025,3,3)),date(2025,3,27))
        early=self.row(date(2025,3,27),"preclose","QQQ","STK","","",1,100,101,100)
        early.update(session_close="13:00",timestamp=datetime.combine(date(2025,3,27),time(12,55),NY).isoformat())
        self.rows=[early]
        self.write()
        calendar.check(QuoteBook(self.quotes))


if __name__=="__main__":
    unittest.main()
