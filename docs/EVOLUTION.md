# Engineering evolution

[简体中文](演进记录.md) · **English** · [Project overview](../README.en.md)

Historical milestones are grouped by delivered decision and may contain several commits from the same study. Dates are commit dates. Verification notes describe the original publication evidence unless explicitly marked as current.

## 2026-12-02 · Unified research entry and replay

Index strategies draw on ETF, historical proxy, factor and valuation data, requiring aligned dates and return definitions while vendor snapshots stay local. Portfolio definitions, shared backtests, input fingerprints, machine-readable results and an independent verifier were organized into one study entry point.

Commits [fd6a03b](https://github.com/KAMCHIU-LAB/equity-index-research/commit/fd6a03b649346055a8220e0bf087658bf6e9d4d9) · [e920616](https://github.com/KAMCHIU-LAB/equity-index-research/commit/e9206165706f922b543654663fffafb9470618d8)

Evidence [Long-horizon allocation study](../finance/research/long-term-index-portfolios/README.md) · [Inputs and replay](../REPRODUCE.md) · [Independent verifier](../finance/research/long-term-index-portfolios/verify.py)

Original commit record: frozen-data replay, code syntax, release-tree and report-link checks.

## 2026-12-04 to 2026-12-05 · Bilingual reproducible architecture

Multiple studies reuse backtests, prices and derived results, so readers needed dependency, execution and proxy-data boundaries. Bilingual entry points and replay guides were maintained, with architecture diagrams locating shared modules, inputs and outputs alongside checked commands and result links.

Commits [ce07bbf](https://github.com/KAMCHIU-LAB/equity-index-research/commit/ce07bbf27e51fa48ef23f2f02c37e6d2d780c5db) · [06f0d4f](https://github.com/KAMCHIU-LAB/equity-index-research/commit/06f0d4fc2dd709151060ac09dbeb53bb39513b72)

Evidence [Chinese entry](../README.md) · [English replay](../REPRODUCE.en.md)

Original commit records: published JSON values, bilingual command parity, Mermaid and local-link checks.

## 2026-12-05 · CNY cash-flow constraints

CNY contribution research involves cash flows, spending horizons, currency effects and risk preferences that a single USD return metric cannot capture. Candidate plans were compared with SPY on common terms, with bilingual decision reports and explicit boundaries between historical evidence and unverified execution costs.

Commits [e4fc401](https://github.com/KAMCHIU-LAB/equity-index-research/commit/e4fc40162f059fd96c0ef67082b11a90deb6d44e) · [e52b5be](https://github.com/KAMCHIU-LAB/equity-index-research/commit/e52b5bea454ac89fb2e44cab3b9b5b767a6e0b2d) · [01fc193](https://github.com/KAMCHIU-LAB/equity-index-research/commit/01fc193a5be293afe90c69d8444f83ae79c75bbc) · [b8a7de9](https://github.com/KAMCHIU-LAB/equity-index-research/commit/b8a7de9abe748526c63bb292bb1208a4ba9b20ce) · [4be7074](https://github.com/KAMCHIU-LAB/equity-index-research/commit/4be70746fdfc7aa6b619250a27913c12ddca61cb)

Evidence [CNY investing report](../finance/research/long-term-index-portfolios/cny-payroll-investing-zh.md) · [English report](../finance/research/long-term-index-portfolios/cny-payroll-investing-en.md)

Original commit records: checked archival source tables, summary figures and bilingual links. No new backtest or verification of actual execution charges.

## 2026-12-13 · Cross-repository research navigation

The allocation, credit-risk and market-monitoring projects had separate repositories, visibility and data responsibilities, with dispersed navigation. A shared investment-research index and useful sibling links connected the projects while preserving their distinct responsibilities.

Commits [19203be](https://github.com/KAMCHIU-LAB/equity-index-research/commit/19203be80ed8d4b965d9a895b1ead33baaeeb15a) · [1aef315](https://github.com/KAMCHIU-LAB/equity-index-research/commit/1aef3159f88e36baa360f4e118dec7d6038b0cbe)

Evidence [Public investment research suite](https://github.com/KAMCHIU-LAB/equity-market-monitor/blob/main/docs/PROJECT_SERIES.md)

Original commit records: remote README, series index, descriptions and visibility checks.

## 2026-12-20 · Hedge cost and workload audit

SPY/QQQ hedge costs depend on whole-contract sizing, funding, contribution timing and operational frequency, limiting the practical meaning of theoretical protection. These constraints were separated into comparable exploratory experiments with ledgers, monthly activity counts, a calculator and independent offline checks.

Commits [3748b2e](https://github.com/KAMCHIU-LAB/equity-index-research/commit/3748b2e7a3051a562f8cba5c7a0b5e83103b2ad4)

Evidence [Hedge study](../finance/research/spy-qqq-hedge/README.md) · [Monthly activity](../finance/research/spy-qqq-hedge/results/activity.csv) · [Verifier](../finance/research/spy-qqq-hedge/verify.py)

Original commit record: 88 variants, 13 headline windows, 6 starts, 558 original rows and derived ledgers. Historical fills, assignments, taxes and live execution unverified.

## 2026-12-21 · Engineering evolution backfill

Release notes and study records were distributed across documents, making sequential review of engineering decisions and their rationale costly. A bilingual evolution timeline was backfilled from published commits and verification evidence, with the same entry point intended for subsequent versions.

Current checks: bilingual links, historical commit references, passed offline verification of published derived hedge tables and documentation diff check.

For each version merged to GitHub, append or update the corresponding milestone with up to two sentences describing the problem and engineering decision, plus the commit references and verified outcomes.

## 2026-12-21 · Research and trading execution alignment

The earlier experiment estimated premiums from volatility, leaving historical listings, executable quotes and broker fees without a shared validation path. Historical replay and pre-order review now share SIP/OPRA quote fields, the market calendar, whole-contract sizing and cash budgets and stop on missing data.

Evidence [Execution specification](../finance/research/spy-qqq-hedge/EXECUTION.en.md) · [Synthetic tests](../finance/research/spy-qqq-hedge/test_quote_replay.py)

Checks: 13 synthetic tests and offline verification of the original derived tables; complete historical quotes, live IBKR accounts and fills remain pending.

## 2026-12-21 · Hedge budget sensitivity and operational dependencies

The fixed 0.75% allocation constrained protection, and increasing it may erode compounding due to contract sizing and execution costs. The 297 frozen experiments vary budget, sample, friction and capital; the default remains 0.75%, with a configurable external-quote replay budget and explicit dependencies for daily screening and actual IBKR execution.

Evidence [Budget study](../finance/research/spy-qqq-hedge/BUDGET.en.md) · [Results](../finance/research/spy-qqq-hedge/results/budget_sensitivity.csv)

Checks: 297 model-priced experiments and 14 synthetic quote tests; live brokerage and full historical quote data remain pending.

## 2026-12-23 · China evening purchases and signal timing

The daily alert ran before the U.S. close, so some “next session open” prompts arrived after that execution had passed; hedge and month-end review times also fell in early morning China time. Reports now wait for the latest completed session and the 16:15 ET Cboe close, preserve equity fills at the next U.S. session's 09:30 ET opening with China-time conversion, and flag pre-close transactions as unavailable for evening-only execution unless the replay is rerun.

Evidence: [Purchase rules](../finance/research/spy-qqq-hedge/README.en.md) · [Execution convention](../finance/research/spy-qqq-hedge/EXECUTION.en.md)

Checks: bilingual timing notes cross-checked against the replay timestamps; no strategy code or backtest returns changed.
