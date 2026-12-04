# 美股与全球指数投资研究

[English](README.en.md) · **简体中文**

*U.S. and Global Equity Index Research*

围绕长期指数投资的可复算研究。用同窗总回报比较市场和策略，用长期样本检验近期领先能否复现，再用因子和事件研究解释差异。

Reproducible research on long-term index investing, covering portfolio design, U.S. versus global equity exposure, valuation, and factor behavior. Reports are in Chinese and include Python scripts and machine-readable results.

## 长期配置与收益来源

| 研究问题 | 报告 |
|---|---|
| 十种公开指数投资策略，同一时期结果如何？ | [十种长期指数策略](finance/research/long-term-index-portfolios/README.md) |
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
