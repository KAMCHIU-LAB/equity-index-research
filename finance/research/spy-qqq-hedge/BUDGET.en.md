# Annual hedge budget sensitivity

**English** · [简体中文](BUDGET.md) · [Main study](README.en.md) · [External quote execution](EXECUTION.en.md)

## Decision

Keep **0.75%** as the default annual gross opening budget. Test 1.00% as an alternative for greater drawdown reduction, subject to validation with actual quotes and fees. The base is start-of-year portfolio value plus the first trading day's deposit; hedge profits do not replenish the allowance. A $100,000 portfolio has a $750 budget at 0.75% and $1,000 at 1%.

The 297 frozen-data experiments share purchase timing, risk signals, whole QQQ spreads and funding assumptions, varying the budget, friction, starting capital and sample window. Premiums remain model-priced. Complete historical OPRA quotes and actual IBKR fills are unavailable. The budget constrains gross entry funding, while losses also depend on execution, fees and account constraints.

## Results

Initial capital of $100,000, monthly contributions of $1,000 and 5% adverse execution on each option leg. Annualized returns and maximum drawdowns are percentages.

| Annual cap | 2010–2026 return | Drawdown | 2022–2026 return | Drawdown | 2005–2009 return |
|---:|---:|---:|---:|---:|---:|
| 0% | 15.88 | -30.68 | 11.01 | -29.43 | 1.72 |
| 0.25% | 15.89 | -29.86 | 10.99 | -29.01 | 1.74 |
| 0.50% | 15.96 | -29.03 | 11.38 | -27.92 | 1.81 |
| **0.75%** | **16.17** | **-28.19** | **11.87** | **-25.82** | **1.84** |
| 1.00% | 16.22 | -27.54 | 11.75 | -25.85 | 1.71 |
| 1.25% | 16.12 | -27.52 | 11.94 | -25.04 | 1.64 |
| 1.50% | 15.98 | -27.51 | 11.51 | -26.33 | 1.58 |
| 2.00% | 15.84 | -27.50 | 11.33 | -26.79 | 1.52 |
| 3.00% | 15.72 | -27.49 | 11.46 | -26.29 | 1.53 |

The 0% case is timed purchases without hedging. The previously published four-purchase DCA baseline was 15.89% with -30.68% drawdown in the full window, and 11.02% with -29.47% drawdown in the recent window. At 1%, the full-window annualized return improves by just 0.05 percentage points over 0.75%, and drawdown by 0.65 points; the recent results deteriorate. Above 1.25%, drawdown improvements in the full window flatten as gross premiums increase.

| Adverse execution at 10% per leg | 2010–2026 return / drawdown | 2022–2026 return / drawdown | 2005–2009 return |
|---:|---:|---:|---:|
| 0.75% | 16.03% / -28.72% | 11.80% / -25.95% | 1.79% |
| 1.00% | 16.10% / -27.99% | 11.62% / -26.13% | 1.64% |
| 1.25% | 15.97% / -27.96% | 11.56% / -26.29% | 1.56% |

Across 18 overlapping five-year starts (2005–2022, last window through November 2026), 0.75% improves annualized returns in 11 windows and drawdown in 16. At 1%, the counts are 10 and 17. Average annualized improvements are 0.273 and 0.293 percentage points respectively. These windows share trading sessions and are dependent.

With $50k, $100k, $200k and $500k in 2022–2026, annualized returns at 0.75% are 11.00%, 11.87%, 11.91% and 11.94%, compared with 10.88%, 11.75%, 11.97% and 12.15% at 1%. Increasing the cap did not improve the $50k case's maximum drawdown, reflecting whole-contract and notional coverage constraints at trigger times.

## Reproduce and validate on actual quotes

Use the fingerprinted inputs and original dependencies. From the repository root:

```sh
study=finance/research/spy-qqq-hedge
python3.12 "$study/budget_study.py" --output /tmp/hedge-budget-study
```

[297 experiments](results/budget_sensitivity.csv) · [Annual returns](results/budget_annual_returns.csv) · [Study script](budget_study.py)

For external quotes, add `--annual-budget 0.01` to the `compare` command in the [execution guide](EXECUTION.en.md); the default is 0.0075. A complete paired external-quote replay is required to validate a changed budget.

Daily cloud-based screening and broker execution are two operational stages. Repository replay and pre-order review need private quote and account inputs. An independent cloud schedule can issue daily candidate alerts and explicitly identify missing inputs and the pre-order checks required.
