# 美股与全球指数投资研究

[English](README.en.md) · **简体中文** · [工程演进记录](docs/演进记录.md)

本项目属于 [KAMCHIU 投资研究工具系列](https://github.com/KAMCHIU-LAB/equity-market-monitor/blob/main/docs/PROJECT_SERIES.md)，聚焦长期指数配置与估值；配套的标普信用风险择时研究见 [S&P 500 择时研究](https://github.com/KAMCHIU-LAB/sp500-timing-research)，个股与市场观察见 [Equity Market Monitor](https://github.com/KAMCHIU-LAB/equity-market-monitor)。

*U.S. and Global Equity Index Research*

围绕长期指数投资的可复算研究。用同窗总回报比较市场和策略，用长期样本检验近期领先能否复现，再用因子和事件研究解释差异。

Reproducible research on long-term index investing, covering portfolio design, U.S. versus global equity exposure, valuation, and factor behavior. Reports are in Chinese and include Python scripts and machine-readable results.

## 架构与调用链

```mermaid
flowchart LR
    A[本地 ETF 与指数行情] --> B[组合回测、持有期与全球配置]
    A --> C[因子归因]
    D[French 因子档案] --> C
    E[Shiller 工作簿] --> F[CAPE 与实际收益研究]
    B --> G[研究结果 JSON]
    C --> G
    F --> G
    G --> H[发布报告与图表]
    A --> I[verify.py 独立复算 ETF 比较]
    K[本地行情、宽度、利率和波动率] --> L[标普与纳指组合模拟]
    L --> M[衍生交易记录与实验结果]
    M --> N[离线核验与耗时估算]
    O[SIP 与 OPRA 报价及日线] --> P[统一报价核算]
    P --> Q[历史回放与下单前复核]
    J[已发布 ETF 结果] --> I
```

复现时从仓库根目录运行对应的 Python 3.12 研究脚本。持有期研究、全球配置和因子归因复用回测模块的行情或组合函数。缺少 ETF 缓存时，回测调用 `curl` 获取行情。因子归因依赖 NumPy 和 SciPy，CAPE 工作簿依赖 xlrd，重新生成图表使用 Matplotlib。 [运行命令](REPRODUCE.md) · [组合回测](finance/research/long-term-index-portfolios/backtest.py) · [因子归因](finance/research/long-term-index-portfolios/attribution.py) · [估值研究](finance/research/long-term-index-portfolios/cape_study.py) · [ETF 核验](finance/research/long-term-index-portfolios/verify.py)

仓库随附报告、图表、衍生结果和原始输入的 SHA-256 指纹。供应商原始文件保存在本地 `raw/`，下载后可先核对指纹，确认是否匹配发表时的快照。 [研究索引](finance/research/long-term-index-portfolios/README.md)

## 有价值的项目探究 · 标普与纳指各半，买保护值得吗？

[双指数择时与期权对冲](finance/research/spy-qqq-hedge/README.md)把整张合约门槛、保费来源和执行时间放在同一组对照中。88 组探索之后，候选方案在 13 个重叠窗口中有 12 个回撤更小，7 个年化跑赢定投。期权价格采用模型估算。[离线核验](finance/research/spy-qqq-hedge/verify.py) · [每月触发统计](finance/research/spy-qqq-hedge/results/activity.csv)

分批股票买入按下一美股交易日 09:30 ET 开盘回放，换算为中国时间冬令时 22:30、夏令时 21:30；期权与月底收尾采用收盘前时点，属于另一执行窗口。[中英文时区与执行口径](finance/research/spy-qqq-hedge/EXECUTION.md)

新版增加统一的实际报价执行口径，历史回放与 IBKR 下单前复核共用合约、买卖价、费用和资金约束计算。已通过合成数据测试，真实历史报价复算待取得完整数据。[执行口径与运行指南](finance/research/spy-qqq-hedge/EXECUTION.md)

[年度保费预算研究](finance/research/spy-qqq-hedge/BUDGET.md)检验 0–3% 的预算及交易成本压力，默认 0.75%。

## 长期配置与收益来源

| 研究问题 | 报告 |
|---|---|
| 十种公开指数投资策略，同一时期结果如何？ | [十种长期指数策略](finance/research/long-term-index-portfolios/README.md) |
| 人民币工资定投、十年支出与约 30% 回撤如何一起考虑？ | [人民币定投决策报告](finance/research/long-term-index-portfolios/cny-payroll-investing-zh.md) · [English report](finance/research/long-term-index-portfolios/cny-payroll-investing-en.md)
| 十年、二十年、三十年，结果对起点和数据口径有多敏感？ | [长期期限核验](finance/research/long-term-index-portfolios/horizons-zh.md) |
| VOO 做核心，配多少 SCHD、SPMO 会改变结果？ | [宽基与风格仓](finance/research/long-term-index-portfolios/style-sleeve-zh.md) |
| VOO 还是 VTI？ | [美国底仓对比](finance/research/long-term-index-portfolios/us-core-zh.md) |
| VT、VTI、VOO，选美国还是全球？ | [美国与全球宽基](finance/research/long-term-index-portfolios/global-core-zh.md) |
| SCHD、SPMO 的收益来自哪些风格？ | [两套基准的因子归因](finance/research/long-term-index-portfolios/attribution-zh.md) |
| 大盘急跌后反弹，SPMO 会不会掉队？ | [反弹事件研究](finance/research/long-term-index-portfolios/rebound-zh.md) |
| 美股估值很贵时，随后十年的购买力回报如何？ | [CAPE 与十年实际回报](finance/research/long-term-index-portfolios/cape-zh.md) |

ETF 研究主要截至 2026 年 11 月 30 日。学术因子和 Shiller 估值研究截至 2026 年 9 月。各报告注明使用的基金、指数或学术代理、收益口径和数据来源。[复算说明](REPRODUCE.md) · [研究选题索引](finance/research/long-term-index-portfolios/equity-research-menu-zh.md)

## 标普 500 风险管理专题

[标普信用压力撤离告警](https://github.com/KAMCHIU-LAB/sp500-timing-research)检验标普动量转负、信用利差走阔时的风险告警。专题仓库维护冻结协议、回测代码和核验脚本。先看[四个历史区间、门槛试验与 2008 年贡献](https://github.com/KAMCHIU-LAB/sp500-timing-research/blob/main/docs/window-threshold-report-zh.md)，再看[数据来源与回放方式](https://github.com/KAMCHIU-LAB/sp500-timing-research/blob/main/docs/data-and-replay.md)。

## 市场监测工具

[Stock Monitor](https://github.com/KAMCHIU-LAB/equity-market-monitor)读取并分析市场数据，提供终端报告和数据质量检查。适合查行情与诊断数据，历史策略结论见上面的研究报告。
