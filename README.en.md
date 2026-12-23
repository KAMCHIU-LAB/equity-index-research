# Equity Index Research

**English** · [简体中文](README.md) · [Engineering evolution](docs/EVOLUTION.md)

Part of the [KAMCHIU Investment Research Suite](https://github.com/KAMCHIU-LAB/equity-market-monitor/blob/main/docs/PROJECT_SERIES.md), focused on long-horizon index allocation and valuation. See [S&P 500 Timing Research](https://github.com/KAMCHIU-LAB/sp500-timing-research) for a separate credit-risk timing study and [Equity Market Monitor](https://github.com/KAMCHIU-LAB/equity-market-monitor) for watchlist and market observations.

How much of a portfolio's historical return came from the market it held, the style it tilted toward, or the choice to rebalance? These studies compare portfolios over common trading dates using total returns. They distinguish actual fund histories from index and academic proxies.

## Architecture and execution

```mermaid
flowchart LR
    A[Local ETF and index prices] --> B[Portfolio backtests, horizons and global allocation]
    A --> C[Factor attribution]
    D[French factor archives] --> C
    E[Shiller workbook] --> F[CAPE and real return study]
    B --> G[Study result JSON]
    C --> G
    F --> G
    G --> H[Published reports and figures]
    A --> I[verify.py independently replays ETF comparisons]
    K[Local ETF, breadth, rate and volatility files] --> L[SPY and QQQ simulation]
    L --> M[Derived trades and experiment tables]
    M --> N[Offline checks and workload estimates]
    O[SIP and OPRA quotes and daily signals] --> P[Shared execution calculation]
    P --> Q[Historical replay and pre-order review]
    J[Published ETF results] --> I
```

Run the Python 3.12 study scripts from the repository root. The holding-period study, global allocation and factor attribution reuse price or portfolio functions from the backtest module. The backtest calls `curl` when ETF prices are missing from the cache. Factor attribution uses NumPy and SciPy, the CAPE workbook uses xlrd, and chart regeneration uses Matplotlib. [Replay commands](REPRODUCE.en.md) · [Portfolio backtest](finance/research/long-term-index-portfolios/backtest.py) · [Factor attribution](finance/research/long-term-index-portfolios/attribution.py) · [Valuation study](finance/research/long-term-index-portfolios/cape_study.py) · [ETF verifier](finance/research/long-term-index-portfolios/verify.py)

The repository includes reports, figures, derived results and SHA-256 fingerprints of the original inputs. Vendor files live in a local `raw/` directory. Compare fingerprints to determine whether a download matches the published snapshot. [Study index](finance/research/long-term-index-portfolios/README.md)

## Featured research project · SPY and QQQ downside protection

[What does a hedge cost in money and time?](finance/research/spy-qqq-hedge/README.en.md) The study tests 88 variants and shows why whole-contract sizing, cash availability and the choice of expiry matter. Across 13 overlapping windows, the selected simulation had a smaller drawdown than regular investing in 12 and a higher annualized return in 7. Prices are modeled. [Check the results offline](finance/research/spy-qqq-hedge/verify.py) · [Monthly activity](finance/research/spy-qqq-hedge/results/activity.csv)

Equity tranches replay at the next U.S. session's 09:30 ET open, or 22:30/21:30 China time in standard/daylight time. Options and month-end sweeps use a separate pre-close window. [Bilingual timing and execution convention](finance/research/spy-qqq-hedge/EXECUTION.en.md)

The aligned quote path shares contract selection, bid/ask pricing, fees and funding constraints between historical replay and IBKR pre-order review. Synthetic tests have passed; a licensed historical quote replay is pending. [Execution specification and commands](finance/research/spy-qqq-hedge/EXECUTION.en.md)

[Annual hedge budget sensitivity](finance/research/spy-qqq-hedge/BUDGET.en.md) examines 0–3% caps and execution friction, retaining a 0.75% default.

## Start with a comparison

In the published 2,800-trading-day sample ending November 30, 2026, an initial $10,000 split equally between SCHD and SPMO grew to $49,149 with annual rebalancing and $48,636 if left alone. VOO reached $43,768. The $513 gap between the first two portfolios measures the effect of rebalancing in that sample. The comparison with VOO also changes the holdings. Across the ten complete calendar years 2016–2025, the rebalanced pair and VOO returned 14.90% and 14.80% annualized. The result depends on the window. [Published study and tables, Chinese](finance/research/long-term-index-portfolios/README.md) · [Machine-readable results](finance/research/long-term-index-portfolios/results.json)

| Research question | What to inspect |
| --- | --- |
| How do ten published strategies compare on the same dates? | [Portfolio definitions](finance/research/long-term-index-portfolios/portfolios.json) and [comparison results](finance/research/long-term-index-portfolios/results.json) |
| How should CNY contributions, ten-year spending, and a drawdown near 30% be balanced? | [English decision report](finance/research/long-term-index-portfolios/cny-payroll-investing-en.md) · [简体中文](finance/research/long-term-index-portfolios/cny-payroll-investing-zh.md)
| Does recent leadership persist across 10-, 20- and 30-year windows? | [Horizon results](finance/research/long-term-index-portfolios/horizon-results.json) and [source/proxy discussion, Chinese](finance/research/long-term-index-portfolios/horizons-zh.md) |
| How much does a dividend or momentum sleeve change a VOO portfolio? | [Style allocations](finance/research/long-term-index-portfolios/style-sleeve-results.json) |
| How do U.S. large caps compare with the total U.S. market and global equities? | [U.S. comparison](finance/research/long-term-index-portfolios/us-core-results.json) and [global comparison](finance/research/long-term-index-portfolios/global-core-results.json) |
| Which factor exposures explain SCHD and SPMO returns? | [Attribution results under two benchmarks](finance/research/long-term-index-portfolios/attribution-results.json) |
| How did momentum behave after sharp market falls? | [Rebound event study](finance/research/long-term-index-portfolios/rebound-results.json) |
| How did starting CAPE relate to subsequent ten-year real returns? | [Valuation results](finance/research/long-term-index-portfolios/cape-results.json). The 34 completed observations with starting CAPE at least 35 cluster in 1998–2001. |

ETF studies generally end November 30, 2026. The academic-factor and Shiller valuation inputs end in September 2026. Overlapping windows share trading days. Read their counts alongside sample dates before drawing conclusions.

## Reproduce a study

Inspect the published JSON directly, or use Python 3.12 to rebuild from upstream inputs. The English guide covers dependencies, cache locations, input fingerprints and the commands for the ETF, factor and valuation studies. [Reproduction guide](REPRODUCE.en.md)

## Related tools and research

- [S&P 500 timing research](https://github.com/KAMCHIU-LAB/sp500-timing-research/blob/main/README.en.md) tests historical credit-stress alerts against buy-and-hold and shows how much the 2008 episode contributed.
- [Equity Market Monitor](https://github.com/KAMCHIU-LAB/equity-market-monitor) provides terminal reports and data-quality checks for individual markets and securities.
