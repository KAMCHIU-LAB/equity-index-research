# What does a hedge add to a 50/50 SPY and QQQ portfolio?

**English** · [简体中文](README.md) · [Research home](../../../README.en.md)

**Featured research project.** With identical cash contributions, test how much depends on purchase timing, the cost of protection and the ability to buy a whole spread. In 13 overlapping windows the selected simulation reduced drawdown in 12 and outperformed regular contributions in 7. The project measures the work required to act on the signals. Executable option returns still need validation.

**2026-12-21 execution alignment.** The [shared external-quote path](EXECUTION.en.md) applies identical quote fields, bid/ask prices, contract specifications, funding and fee rules to historical replay and IBKR pre-order review. The 16.17% result below comes from the original model experiment; complete historical quote validation is pending.

## Architecture and execution

```mermaid
flowchart LR
  A[12 local inputs and fingerprints] --> B[study.py checks the snapshot]
  B --> C[engine.py generates purchase and risk signals]
  C --> D[Whole spreads, cash flows and unit value]
  D --> E[Eight derived tables]
  G[SIP and OPRA quotes, daily signals and calendar] --> H[Shared quote calculation]
  H --> I[Historical replay and broker pre-order review]
  E --> F[verify.py checks trades and estimates time]
```

[Experiments](study.py) · [Portfolio engine](engine.py) · [Tables](results) · [Offline checks](verify.py) · [Sizing calculator in Chinese](calculator.html) (download and open locally)

[Annual budget sensitivity](BUDGET.en.md) (297 frozen-data experiments; 0.75% default, 1% alternative).

## Outcomes

Each independent start invests $100,000 at the first open and adds $1,000 each month including the first. Stocks start at equal weights and rebalance at the close on the third Friday of August, moved back for holidays. Annualized time-weighted returns and peak-to-trough drawdowns use daily unit values adjusted for deposits. Final balances include deposits and exclude tax.

| Period | Strategy | Annualized | Max drawdown | End USD |
|---|---|---:|---:|---:|
| Jan 2010–Nov 2026 | Four monthly purchases | 15.89% | −30.68% | 2,154,428 |
| Same | Timed purchases only | 15.88% | −30.68% | 2,152,211 |
| Same | Earlier whole-contract policy | 15.98% | −28.68% | 2,193,430 |
| Same | **Pooled hedge, monthly cash first** | **16.17%** | **−28.19%** | **2,247,892** |
| Jan 2022–Nov 2026 | Four monthly purchases | 11.02% | −29.47% | 256,870 |
| Same | Earlier whole-contract policy, no entries | 11.01% | −29.43% | 256,703 |
| Same | **Pooled hedge, monthly cash first** | **11.87%** | **−25.82%** | **262,863** |
| 2005–2009 | Four monthly purchases | 1.75% | −53.64% | 172,931 |
| Same | Pooled hedge, monthly cash first | 1.84% | −52.18% | 173,886 |

The earlier fractional model recorded 27 entries after the 2022 restart and ended at $263,327, $464 ahead of the selected policy. Its cap of half of each ETF sleeve separately prevented any whole spread from opening. The new policy pools the notional limit across both sleeves, introducing basis risk. Expiration and exit rules also changed.

## Protocol

**Time zone and purchase timing.** A daily report uses the most recent completed U.S. session, not simply the previous calendar day. Calculate after 05:25 China time so the 16:15 ET Cboe VIX/VXN closes can be available; defer if required data is incomplete. A triggered equity tranche uses the next U.S. trading day's 09:30 ET opening snapshot: 22:30 China time in U.S. standard time or 21:30 during daylight time. Weekends and exchange holidays move execution to the next U.S. session, so the purchase may fall on a later China calendar date than the report.

1. Split purchases equally between ETFs. The first third follows an RSP daily low at least 1% below the previous close, at the next open or by the third Friday open. After that purchase, a low at least 5% below the prior month-end close triggers the second third at the next open. After the second fill, buy the last third at the next open if both ETFs are at least 10% below their respective closing highs and breadth is extremely weak. Sweep the balance at month-end close. The regular comparator buys equal amounts on the 1st, 8th, 15th and 22nd or next session.
2. Both indices must have at most 15% of constituents above both the 20- and 50-day averages with all four measures flat or falling, or meet the same threshold on 50- and 200-day averages with both 50-day measures flat or falling. Missing values do not trigger a purchase. RSP is a signal only.
3. Both ETFs must close below their own falling 20-day SMA and EMA, with VIX ≤ 30 and VXN ≤ 37.5. Check costs when flat and eligible for a new episode. On the next session buy a QQQ 95% put and sell an 85% put at the same expiry. Round signal-close strikes to the nearest dollar. Use the first Friday at least 21 days from entry, moved back for holidays.
4. Limit gross opening expense to 0.75% of prior year-end assets plus the first deposit, calculated on the combined amount. Use uninvested monthly cash first, scale down remaining purchases and fund any shortfall with proportional ETF sales. Round down the smaller of affordable spreads and prepayment equity divided by 200 times the QQQ price. Skip if zero. Monthly cash alone paid for 14 of 16 recent entries. The other two needed $338 in sales combined. The growing long-run account required sales at 26 entries.
5. Exit both legs the session after QQQ closes above both rising averages, or one trading day before expiry, whichever comes first. Wait for recovery before rearming. Split positive net proceeds equally between the two ETFs and charge negative closing costs to the portfolio. Gains do not reset the annual limit. A 50% notional cap does not guarantee a 50% loss reduction.

The evening window for equity tranches does not apply to hedges or the month-end sweep. The execution study reviews options and sweeps month-end cash at 15:55 ET (12:55 on early closes), which is early morning in China. If that window is unavailable, the original backtest must not be presented as an evening-execution result; changing the fill time requires a new replay.

## Trigger frequency and time budget

| Measure | Long run, 203 months | Restart, 59 months |
|---|---:|---:|
| Trading sessions | 4,253 | 1,232 |
| Prior close passed the trend and volatility screen | 730 | 246 |
| Reviews after position, episode and remaining budget checks | 267 | 110 |
| Simulated entries / exits | 63 / 63 | 16 / 16 |
| Entries per year, prorated | 3.72 | 3.25 |
| Median sessions / calendar days held | 10 / 15 | 11.5 / 17.5 |
| Contribution batches excluding initial investment, reinvestment and rebalancing | 422 | 134 |
| Minutes per month, manual | 61–95 | 61–97 |
| Minutes per month if daily screening is automated | 19–32 | 20–34 |

Annual entry counts after the restart were 2, 3, 3, 5 and 3 through November 2026. Of 59 months, 46 had no entry and 3 had two. One episode can create multiple review days. Prices or contract size can still block an entry. Holding periods run from entry close to exit close. Recovery triggered 11 recent exits and the expiry window triggered 5.

Time estimates add 2–3 minutes per session for screening, 3–5 per two-ETF contribution batch, 2–4 per quote review, 10–15 per entry or exit including funding or reinvestment, 1–2 per held session and 10–15 for the annual rebalance. The automated scenario removes only daily screening. The busiest recent month required an estimated 102–163 manual minutes. Estimates exclude learning, setup, maintenance, waiting for fills, assignments and tax reporting. No live alerts or orders are deployed. [Monthly counts](results/activity.csv) · [Matched spreads](results/spreads.csv)

## Limits and evidence

- [32 initial and 56 follow-up variants](results/experiments.csv) each span four periods. Budget and execution sensitivities followed. The selected parameters reflect repeated historical inspection. The 2005–2009 stress run is retrospective.
- [Annual returns](results/annual.csv) show outperformance in 6 of 17 calendar periods. Omitting 2020 and 2022 from compounded relative returns leaves a cumulative 4.09% shortfall against regular investing. The [rolling study](results/rolling.csv) starts in 2005. Headline counts use 2010–2022 start years for 13 overlapping windows of 60 months, with 59 months for the last. These counts do not estimate future win probabilities.
- [Sensitivity](results/sensitivity.csv) shows one extra week to expiration cuts annual returns to 15.72% and 10.82%, both below regular investing. Four regular purchases with the same hedge returned 16.17% and 11.89%, showing little gain from timing. See [initial capital tests](results/capital.csv) and [funding sources](results/funding.csv). The selected policy is called `monthly` in the funding table and `leader` in other comparisons.
- European Black–Scholes marks use VIX/VXN with 3 extra volatility points for the short leg, assumed SPY/QQQ yields of 1.3%/0.6% and lagged three-month Treasury yields. Apply adverse execution of 5% per leg and $0.65 per contract per leg. ETF shares can be fractional with a 0.05% fee. Sizing and execution use the same next-close estimate. Historical listings, actual bid/ask prices, market depth, early assignment and taxes remain unverified. See [OCC specifications](https://www.theocc.com/clearance-and-settlement/clearing/etf-options) and [OIC spread risks](https://www.optionseducation.org/strategies/all-strategies/bear-put-spread).

## Reproduce

From the repository root, check trade pairs, window counts and estimated time with the Python 3.12 standard library. This requires only the published tables.

```sh
study=finance/research/spy-qqq-hedge
python3.12 "$study/verify.py"
```

For a complete replay, supply the [12 fingerprinted inputs](inputs.sha256) in `HEDGE_INPUTS` (default `raw/spy-qqq-hedge`). No account credentials are needed. The following versions were tested. Use `--allow-revisions` explicitly to accept changed hashes. Results may differ.

```sh
python3.12 -m pip install numpy==2.5.1 pandas==3.0.5 scipy==1.18.0
python3.12 "$study/study.py" --output /tmp/spy-qqq-replay
python3.12 "$study/verify.py" --compare /tmp/spy-qqq-replay
```

- Three ETF `*_long.csv` files cover SPY, QQQ and RSP from 2009 with `date,open,high,low,close,adj,aopen`. The last two are adjusted close and adjusted open on the same basis. The 2004–2008 `early_etfs.csv` uses ticker-prefixed fields such as `SPY_close` adjusted consistently at the 2009 splice. Align and sort all sessions, keeping 2004 for warm-up.
- [Cboe volatility histories](https://www.cboe.com/tradable-products/vix/vix-historical-data/) use `DATE,CLOSE` with month/day/year. [Early VXN](https://fred.stlouisfed.org/data/VXNCLS) uses `date,VXNCLS` with at least 70 overlapping sessions. [Treasury yields](https://fred.stlouisfed.org/series/DGS3MO) use `observation_date,DGS3MO`.
- Two breadth CSVs from 2007 use `date,above_50_day,above_200_day`. Two JSON files have a `series` array of `date,above20,above50`. Breadth uses 0–100. Other dates use year-month-day. Vendor files stay local. Hashes identify the snapshot.
