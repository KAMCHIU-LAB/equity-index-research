# Ten-Year Investing Decision Report: CNY Contributions, an S&P 500 Baseline, and the Silicon Valley Scholar Strategy

**Market data through 2026-11-30.** [简体中文](cny-payroll-investing-zh.md)

## Decision

If a maximum drawdown of about 30% remains the main preference, the closest tested allocation is **40% SPY / 60% CNY cash**: median ending value across rolling ten-year contribution accounts was about **CNY 156,270**, and the historical maximum drawdown of the target-weight portfolio was **−28.89%**. For somewhat more equity exposure, consider **45% / 55%** (CNY 161,520; −31.96%) or **50% / 50%** (CNY 166,934; −34.93%).

**100% SPY is the return benchmark, but does not fit a drawdown target near 30%**: its median ten-year contribution-account ending value was CNY 232,169, while the historical maximum drawdown was −59.19%. The earlier shortlist of 80%, 100%, and 60% SPY prioritized growth; if an approximately 30% drawdown is part of the ranking, 40%, 45%, and 50% better match the stated preference. An 80% SPY / 20% CNY-cash portfolio still had a −50.58% historical drawdown.

The moderate Silicon Valley Scholar allocation did beat SPY in the latest common decade and remains a valid technology-tilt candidate. It is not the default benchmark because of its technology and semiconductor concentration, short and overlapping contribution history, and only months of post-publication observations. Recent outperformance is not a guarantee.

## CNY contributions, USD investment, CNY withdrawals

The common illustration invests CNY 1,000 per month for 120 months, or CNY 120,000 in nominal contributions. Each contribution buys SPY at the close of the first U.S. trading day after the 15th; distributions are reinvested, and proceeds are sold and converted back to CNY at the end. The 204 ten-year start dates run from 2000-01 through 2016-12. Adjacent windows share most of their market history and are not independent experiments.

| Allocation | Median ten-year ending value | Historical maximum drawdown of holdings |
|---|---:|---:|
| 100% SPY | CNY 232,169 | −59.19% |
| 80% SPY / 20% CNY cash | CNY 204,025 | −50.58% |
| 60% SPY / 40% CNY cash | CNY 178,437 | −40.54% |
| 50% SPY / 50% CNY cash | CNY 166,934 | −34.93% |
| 45% SPY / 55% CNY cash | CNY 161,520 | −31.96% |
| **40% SPY / 60% CNY cash** | **CNY 156,270** | **−28.89%** |
| 35% SPY / 65% CNY cash | CNY 151,182 | −25.71% |
| 30% SPY / 70% CNY cash | CNY 146,241 | −22.41% |

Ending values are medians across 204 rolling ten-year contribution accounts. Drawdowns are daily peak-to-trough losses of target-weight holdings over 2000–2026, rebalanced monthly. These columns measure different things. CNY cash earns zero interest in the model; actual cash yields and execution costs can change the results.

For the 100% SPY windows, the 10th / 50th / 90th percentile ending values were CNY 129,240 / 232,169 / 271,814. The worst ending value was CNY 103,962, the best was CNY 285,915, and 14 of 204 windows ended below CNY 120,000 in nominal contributions. A drawdown greater than 30% occurred in 187 of 204 windows. The full-sample maximum drawdown was −59.19%, from 2007-10 through 2009-03. Monthly investing spreads purchase dates but does not remove market losses.

## Why compare the Silicon Valley Scholar strategy instead of simply adopting it?

The published moderate allocation is **50% S&P 500, 25% information technology, and 25% semiconductors**. This study uses VOO, VGT, and SMH as representatives. “Moderate” is relative to the author’s all-technology aggressive version; it is still an all-equity portfolio. [Original public article](https://www.wenxuecity.com/blog/202607/80634/5857.html)

| Same-period CNY contribution account | Ten-year ending value | Maximum drawdown of account unit value |
|---|---:|---:|
| 2016-12 to 2026-11: SPY | CNY 247,499 | −32.64% |
| Same period: moderate allocation, new contributions at target weights | CNY 363,118 | −31.40% |
| Same period: aggressive allocation | CNY 478,738 | −34.60% |

Over this decade, the moderate allocation ended CNY 115,619 above SPY and had a maximum drawdown about 1.24 percentage points smaller. That is a favorable result, but there is only one common decade. The moderate strategy has 60 rolling contribution windows, starting from 2012-01 through 2016-12; they overlap heavily. Its median ending value was CNY 357,829, compared with CNY 247,660 for SPY on the same start dates, and it led in all 60 windows. The article specifying the weights was published on 2026-07-09, so there were only about five months of post-publication observations at the data cutoff.

VGT and SMH overlap with S&P 500 constituents, concentrate exposure in technology and chips, and can drift in a buy-and-hold portfolio. If an investor deliberately wants that tilt and can tolerate prolonged underperformance relative to SPY, the moderate allocation is a candidate. If broad diversification, a simple rule, and a stable benchmark matter more, SPY is a better starting point. SPY is not guaranteed to deliver the highest future return; the Silicon Valley Scholar strategy adds industry risk rather than providing a free return improvement.

## Common strategies covered and evidence limits

The CNY-matched tests covered SPY; U.S. and global broad-market funds; Nasdaq and technology; dividend and momentum; value and small caps; bonds and cash; commodities and gold; leverage and market timing; and active funds and stock-selection portfolios. Named long-term allocations included Silicon Valley Scholar, Buffett 90/10, JL Collins, Paul Merriman, William Bernstein, Scott Burns, Rick Ferri, David Swensen, and Harry Browne.

In the latest common decade, 24 of 94 fund candidates ended above SPY, as did 115 of 200 stock-selection portfolios. Requiring maximum drawdown no worse than 30% for the same account left six fund candidates and no stock-selection portfolios. In longer history, SPMO was the only fund candidate still near that line across all available history, but this represented only 14 heavily overlapping ten-year start dates and a maximum drawdown near −29.84%. These comparisons use an existing candidate set, not every strategy in the market; fund listing dates constrain coverage, and there is no independent forward sample.

More detail: [ten long-term index strategies](README.md) · [machine-readable backtest results](results.json).

## Spending budget and implementation

- Budget known CNY expenses separately. Keep near-term spending in CNY cash or a low-risk instrument matched to its date; do not count money needed soon as long-term equity capital. A 20% spending cap measured against contributions differs from one measured against future market value; this report does not choose that denominator.
- Apply the SPY / CNY defensive-asset mix from the table to long-term capital. If the goal is a drawdown near 30%, start at 40/60. Consider 45/55 or 50/50 only if a historical drawdown near 32% or 35% is acceptable in exchange for higher historical ending values.
- Contribute in CNY, convert to USD, then buy on a fixed schedule. Review the allocation periodically rather than chasing recent technology or momentum winners. Reduce equity exposure for a specific expense as its due date approaches.
- The model used the New York noon CNY reference rate, carrying the prior observation forward on non-quote days. Assumed costs were 0.03% per currency conversion, 0.10% per securities transaction, and fractional shares. Personal taxes, bank-transfer charges, and fees associated with 投资速递易 were excluded. IBKR says AutoFX typically adjusts the exchange rate by about 0.03%; manual spot currency trades have a minimum commission that may matter for small monthly exchanges. [IBKR AutoFX](https://www.interactivebrokers.com/support/faq/content/autofx-transactions-subject-commissions-commission-642225654) · [IBKR spot-currency commissions](https://www.interactivebrokers.com/support/faq/content/43893342) · [FRED DEXCHUS](https://fred.stlouisfed.org/series/DEXCHUS).

This backtest converts SPY USD total returns to CNY using a reference rate; it does not use actual IBKR fills or verified fees for 投资速递易. Live execution may use CNH, different intraday rates, and account-specific pricing. The modeled costs standardize strategy comparisons; they are not a personal account quote.

Historical medians, drawdowns, and winning-window counts describe only the observed sample. Rolling windows overlap, funds have different listing dates, and some strategies gained attention after strong performance; look-ahead selection and survivorship affect rankings. Adjusted ETF returns include distributions and fund-level expenses but exclude personal taxes. Zero-interest CNY cash is a simplifying assumption. Future exchange rates, cash interest, and transaction charges will change net returns. No fixed allocation guarantees a future drawdown limit.

*Compiled from backtests available on 2026-12-05; market data through 2026-11-30.*
