# Aligning backtest and broker execution inputs

**English** · [简体中文](EXECUTION.md) · [Original study](README.en.md)

## Status

On 2026-12-21 a separate external-quote path was added for historical replay and IBKR pre-order review. The original 16.17% annualized result in [results](results) remains a model-priced experiment. The new path passed synthetic end-to-end tests, but licensed complete contract-level history, broker fills and account records are still unavailable. No replacement historical return is reported. The path does not route orders, subscribe to data, or access accounts.

```mermaid
flowchart LR
    A[Common daily and breadth CSV] --> B[execution_market.py signals]
    C[Exchange session CSV] --> B
    C --> D[execution_quotes.py contract and quote validation]
    E[SIP and OPRA snapshot CSV] --> D
    B --> F[quote_replay.py compare]
    D --> F
    B --> G[quote_replay.py review]
    D --> G
    H[Actual cash, holdings, budget and state] --> G
    F --> I[Matched baseline, equity, trades and fingerprints]
    G --> J[Shared spread and sizing review]
```

## Execution convention

| Field | Historical replay and broker review |
|---|---|
| Daily signals | One consistently sourced regular-session SPY/QQQ/RSP close and RSP low series, with separate dividend-adjusted total-return columns. Official Cboe VIX/VXN closing values and a consistent point-in-time breadth definition. |
| Timestamp | Previous completed session generates the risk signal. Execute/review against the next 15:55 New York snapshot, 12:55 on early closes. Index purchase batches use the next session's 09:30 opening snapshot; month-end residual buys use the pre-close snapshot. Explicit calendar and New York timezone. |
| Contracts | QQQ put strikes at 95%/85% of signal-day close, rounded to whole dollars; first Friday at least 21 days out, moved back for holidays. Require exact standard USD deliverables of 100 shares. Missing contracts halt the evaluation/review, with no nearby-strike or theoretical substitute. |
| Quotes | SIP best bid/ask for ETFs and OPRA best bid/ask for options. Buys cross ask, sells cross bid; both option legs share one timestamp and displayed size is checked. Synchronous midpoints mark the portfolio. |
| Fees | Explicit per-contract per-leg option cost, per-share equity cost and stock order minimum. Same schedule for review and replay, including stock bid/ask and financing friction. Actual IBKR fees may vary by venue, tier and execution. |
| Funding and sizing | Annual gross opening allowance 0.75% of year-opening assets plus that day's flow. Use available cash first and sell proportional stock if needed, or use `--cash-only`. Size limited by allowance, 50% pooled notional, whole contracts and displayed size. Timing buys use one-third, one-half, then all remaining available investment cash; sweep residual at month end. |
| Exit and state | One opening per weakness episode. Close on QQQ recovery or the session before expiry and reinvest positive proceeds equally. Never substitute theoretical expiry settlement for absent market quotes. |

### Signal and execution in China time

- A daily report uses the most recent **completed U.S. trading session**, not mechanically the previous calendar day. Read its close after 05:25 China time, allowing for the official Cboe VIX/VXN close at 16:15 ET. If required data is not published or is incomplete, defer the decision and mark it non-executable.
- Historical equity tranches fill at the next U.S. session's 09:30 ET opening snapshot. That is 22:30 China time during U.S. standard time and 21:30 during daylight time. Weekends and exchange holidays follow the U.S. trading calendar, so the next session may fall on a later China calendar date.
- Hedge entry/exit reviews and the month-end cash sweep remain at 15:55 ET, or 12:55 on early closes. These map to 04:55/03:55 and 01:55/00:55 the following China day (standard/daylight time). They are not evening openings. If the user cannot trade then, treat the result as a research convention, not as an execution matching the backtest; moving fills to an evening session requires a new replay using the same data, fee and funding constraints.

Moving execution from the prior study's next close to five minutes before close is a new convention requiring quote-based validation. Original model results stay available for comparison. Notional coverage does not establish actual delta protection.

The budget defaults to 0.75%; use `compare --annual-budget 0.01` to test the alternative. [297 model-priced budget experiments](BUDGET.en.md) show diminishing benefits from higher caps.

Actual IBKR integration is pending. The code validates supplied fields, timestamp, contract and fee rules without reading a user TWS / IB Gateway session or broker preview. Real-time options watchlist streaming consists of snapshots; real-time options tick-by-tick bid/ask data is unavailable. Snapshot semantics must match historical providers. Actual fees require broker previews and fill receipts, including order minimums, venue fees and sell-side charges. [IBKR data requirements](https://www.interactivebrokers.com/docs/market-data/requirements) · [Streaming data](https://www.interactivebrokers.com/docs/tws-api/doc/md/streaming-data) · [Tick-by-tick limitations](https://www.interactivebrokers.com/docs/tws-api/doc/md/live-ticks) · [Options commissions](https://portal.interactivebrokers.com/en/pricing/commissions-options.php)

## Inputs and provenance

Use Python 3.12 with existing NumPy, pandas and SciPy dependencies. Provide three locally normalized CSVs. No automatic IBKR collection adapter is included; provenance labels are supplied by the input preparer and require verification against licensed originals. Keep licensed data, account identifiers and holdings outside the public repository.

- `daily.csv`: `date,SPY_close,SPY_adj,QQQ_close,QQQ_adj,RSP_close,RSP_low,VIX,VXN,sp20,sp50,sp200,nd20,nd50,nd200,equity_source,vol_source,breadth_source`. Ordered sessions and at least 20 completed warmup sessions before the requested replay. Retain the common history start for peak calculations. Breadth percentages are 0–100; VIX/VXN are index points. Missing breadth that can change a third-batch decision with both drawdowns qualifying halts replay. Preserve the information available as of the signal; avoid retrospective revisions. Use the same history start and definitions in replay and review.
- `calendar.csv`: `session,session_close`, actual regular trading sessions and 16:00/13:00 New York close. Include warmup, replay and the entire potential expiry horizon; omit holidays. See [Nasdaq holiday calendar](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule).
- `quotes.csv`: `session,phase,timestamp,session_close,symbol,expiry,right,strike,multiplier,root,currency,deliverable,bid,ask,bid_size,ask_size,source,feed,data_mode`. Phase `open` or `preclose`, timestamp with UTC offset. For SPY/QQQ stocks use `right=STK`, root matching symbol, `multiplier=1`, `deliverable=1 SPY` or `1 QQQ`, blank expiry and strike, feed `SIP`. For puts use `right=P,root=QQQ,symbol=QQQ,multiplier=100,currency=USD,deliverable=100 QQQ,feed=OPRA`, unexpired standard deliverables. Sizes are shares or whole option contracts, not lots. Use `data_mode=historical` or `real_time`; delayed is rejected. Both stock pre-close quotes are required each session; opening quotes are required for opening buys, plus both exact legs on every required opening review and held day. A zero bid is not assumed executable. A snapshot cannot establish queue priority, future depth or combo matching.
- Optional `flows.csv`: `date,amount` for nonnegative external additions on replay sessions. `--flows` replaces fixed monthly additions; set `--initial 0` to deploy available cash in tranches instead of a starting lump purchase. Defaults reproduce the prior USD 100,000 initial investment and USD 1,000 monthly flows. The compared strategies share identical flows.

Obtain historical option quotes via [Cboe Option Quote Intervals](https://datashop.cboe.com/option-quote-intervals) or another licensed OPRA historical source (the official product offers paid historical data from 2012). Obtain equity SIP quotes including both bid/ask sizes; EOD closes alone are insufficient. Live equivalents are [IBKR market data entitlements](https://www.interactivebrokers.com/docs/market-data/requirements) and [Cboe VIX/VXN history](https://www.cboe.com/tradable-products/vix/vix-historical-data). [IBKR API historical limitations](https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations) exclude expired options, so the old full period cannot be filled from that API. A complete licensed history, supplier verification and broker fill records remain outstanding.

## Run and verify

From the repository root. Fees and dates below illustrate the interface; substitute the account fee schedule and a covered whole-month window. Incomplete input fails the comparison without producing performance results. Output must be a new directory.

```sh
study=finance/research/spy-qqq-hedge
python3.12 -m pip install numpy==2.5.1 pandas==3.0.5 scipy==1.18.0
python3.12 -m unittest discover -s "$study" -p test_quote_replay.py
python3.12 "$study/verify.py"
python3.12 "$study/quote_replay.py" --daily raw/aligned/daily.csv \
  --calendar raw/aligned/calendar.csv --quotes raw/aligned/quotes.csv \
  --option-fee 0.65 --stock-fee-per-share 0.005 --stock-minimum 1 \
  compare --start 2025-03-03 --end 2025-03-31 --output /tmp/aligned-replay
```

`summary.json` records the paired window, SHA-256 input fingerprints, source declarations, fees and metrics; `*_daily.csv` and `*_trades.csv` record daily states and option transactions. `--synthetic` explicitly labels fixture runs; they do not establish historical performance. The suite checks identical opening size and cost in review/replay, no output on missing quote, coverage of held positions, delayed/nonstandard contracts, timestamps and holidays, budget and displayed liquidity.

At the same pre-close time, collect real-time SIP and OPRA snapshots after reconciling cash and holdings. The following example uses hypothetical account values. `--live` requires an as-of snapshot labeled real-time no older than 60 seconds; omit it to diagnose historical snapshots. Derive `--state` from the actual fill ledger: `flat_armed` means eligible for a new cycle, `flat_used` means the cycle has already used its opening, and `active` requires `--expiry --upper --lower --contracts`. Gross opening budget is debited by actual costs and not restored by hedge profit.

```sh
python3.12 "$study/quote_replay.py" --daily raw/aligned/daily.csv \
  --calendar raw/aligned/calendar.csv --quotes raw/aligned/quotes.csv \
  --option-fee 0.65 --stock-fee-per-share 0.005 --stock-minimum 1 \
  review --live --session 2025-03-03 --cash 1000 --spy-shares 150 \
  --qqq-shares 150 --remaining-budget 1100 --state flat_armed
```

Replace the example date with the current session. Output is a read-only quote review; verify combo limit price, actual commissions and buying power in IBKR before placing an order. Reconcile the execution receipt and update state from actual fills. `review` does not replace an ETF batch execution ledger.

## Remaining validations

- Obtain full contract quote and ETF quote history and compare matched windows on shared daily inputs and flows. Quantify differences from model prices, revised execution timing, execution spreads and actual costs.
- The replay uses total-return-equivalent dividend reinvestment, fractional shares and assumed execution against synchronous displayed quotes. Actual distributions, taxes, partial/combination fills, corporate actions, assignment, margin and forced liquidation need broker records. The 60-second check verifies submitted as-of labels, not the feed provider's authenticity or source-exchange timestamps.
- The hedge has limited notional exposure and capped payoff. Model risk, changing cross-index correlation, gaps and systemic drawdowns remain.
