# 回测与券商执行口径对齐

**简体中文** · [English](EXECUTION.en.md) · [原研究](README.md)

## 当前状态

2026-12-21 增加独立的真实报价输入路径，供历史回放和 IBKR 下单前复核共用。原研究 [results](results) 的 16.17% 年化仍属于模型估值实验。本路径已通过合成报价端到端测试，尚无获授权的完整历史逐合约报价、实际券商成交与账户数据，因而暂未生成新的历史收益率。本路径不发送订单、订阅行情或访问账户。

```mermaid
flowchart LR
    A[统一日线及宽度 CSV] --> B[execution_market.py 信号]
    C[交易日历 CSV] --> B
    C --> D[execution_quotes.py 合约及报价校验]
    E[SIP 与 OPRA 报价 CSV] --> D
    B --> F[quote_replay.py compare]
    D --> F
    B --> G[quote_replay.py review]
    D --> G
    H[实际现金、持仓、保费余额及状态] --> G
    F --> I[同窗基准、净值、交易记录与输入指纹]
    G --> J[同一份价差及数量核算、人工核对]
```

## 统一口径

| 项目 | 历史回放与下单复核 |
|---|---|
| 日线 | 正常时段的 SPY、QQQ、RSP 收盘及 RSP 最低价使用一致的供应商系列。信号用非股息复权收盘，独立保留总回报复权列。VIX/VXN 用 Cboe 官方终值，宽度采用同一套定义及成分时间口径。 |
| 时点 | 前一完整交易日产生风险信号，下一交易日 15:55 美东复核和假设成交，提前收市日为 12:55。指数分批买入使用触发后下一交易日 09:30 快照，月底余款使用上述收盘前快照。使用美东时区、明确收市日历。 |
| 合约 | QQQ 95%/85% 的信号日收盘并四舍五入为整数，至少 21 天后的首个周五（假日向前）。要求恰好匹配的标准美元合约，每张交割 100 股，缺失时停止回放或复核；不以附近行权价或理论报价填充。 |
| 报价 | ETF 用 SIP 买一卖一，期权用 OPRA 买一卖一。买入用 ask，卖出用 bid，期权双腿按相同快照计算净借记或净收款，检查报价量。估值用同步中间价。 |
| 费用 | 显式输入每腿每张期权费用、每股证券费用与每笔最低费用。采用相同费用表，计入股票买卖价差及融资所需卖股摩擦。实际 IBKR 费用可能受阶梯、交易所和成交方式影响。 |
| 资金与数量 | 年初资产加当次入金的 0.75% 毛开仓预算；优先现有现金，必要时按比例卖股，或用 `--cash-only` 仅凭现金。实际前收信号与执行快照下名义上限 50%，整数张数、显示报价量和预算共同限制开仓。择时分批使用届时全部可用投资现金的 1/3、1/2、全部，月底投入余额。 |
| 退出及状态 | 同一轮弱势只开仓一次；QQQ 双均线恢复或到期前一交易日复核平仓，正净回款各半再投入。开仓成本和回款按买卖方向核算；不使用到期内在价值补齐缺失报价。 |

### 中国时区的信号与执行

- 每日报告使用最近一个**已完成的美股交易日**，不是机械使用上一自然日。中国时间 05:25 后再读取该日收盘数据，并覆盖 Cboe 16:15 ET 的 VIX/VXN 官方终值；若任何必需数据尚未发布或不完整，延后判断并标为不可执行。
- 股票分批投入的历史回放成交点是下一美股交易日 09:30 ET 的开盘快照。换算到中国时间为冬令时 22:30、夏令时 21:30。周末或休市时按美股交易日历顺延；“下一交易日”可能落在日报之后的下一个中国自然日。
- 对冲开仓/平仓及月底余款的执行复核仍是美东 15:55，提前收市日 12:55；分别约为中国时间次日凌晨 04:55/03:55 和 01:55/00:55（冬令时/夏令时）。这不是晚间开盘时点。用户无法在该时段交易时，结果只能视为研究口径，不能声称其成交与原回测相同；切换到晚间成交须重跑同一数据、费用和资金约束下的回放。

执行时点从旧研究的下一收盘改为收盘前五分钟，是本次对齐的新约定，需要真实报价重新评估。所有模型价格、区间和原始结果保留用于比较。50% 是名义金额上限，实际保护力度随 Delta 而变化。

年度预算默认 0.75%，可用 `compare --annual-budget 0.01` 检验 1% 备选；[297 组预算模型实验](BUDGET.md)显示增加预算的边际收益会下降。

实际 IBKR 对接尚未完成，当前代码验证输入字段、时点、合约和费用规则，未查询用户的 TWS / IB Gateway 或订单预览。期权实时行情使用 watchlist streaming snapshots；实时逐笔 bid/ask API 对期权不可用，快照时间含义须与历史供应商一致。每个订单实际费用需核对券商订单预览和成交回执，包括最低费用、交易场所与卖出监管费用。[IBKR 行情权限](https://www.interactivebrokers.com/docs/market-data/requirements) · [实时行情](https://www.interactivebrokers.com/docs/tws-api/doc/md/streaming-data) · [逐笔限制](https://www.interactivebrokers.com/docs/tws-api/doc/md/live-ticks) · [期权费用](https://portal.interactivebrokers.com/en/pricing/commissions-options.php)

## 输入与数据来源

使用 Python 3.12、原研究依赖 NumPy、pandas、SciPy。三份输入 CSV 均由用户在私有数据目录准备，报价整理为下述规范。本仓库没有自动连接 IBKR 的采集器，数据来源字段是输入方声明，需要与原始行情和授权凭据核验。不要将原始持牌数据、账号或仓位提交到公共仓库。

- `daily.csv`：`date,SPY_close,SPY_adj,QQQ_close,QQQ_adj,RSP_close,RSP_low,VIX,VXN,sp20,sp50,sp200,nd20,nd50,nd200,equity_source,vol_source,breadth_source`。日期升序，至少 20 个已完成交易日预热并保留统一历史高点的起始历史。宽度和 VIX/VXN 以 0–100 的宽度百分比及波动率指数点数表示。缺失宽度与双指数回撤同时影响第三笔时停止回放。不得用后来才发布的历史修订填充当时的快照。实时复核与回放必须沿用相同日线起点、时间区及口径。
- `calendar.csv`：`session,session_close`，美股常规交易日和 `16:00` / `13:00` 美东收市时刻，覆盖预热期、整个回放以及最后一笔可能的到期日之后。休市不列入。参照 [Nasdaq 交易日历](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule)。
- `quotes.csv`：`session,phase,timestamp,session_close,symbol,expiry,right,strike,multiplier,root,currency,deliverable,bid,ask,bid_size,ask_size,source,feed,data_mode`。`phase` 为 `open` 或 `preclose`，时间戳须带 UTC 偏移。`right=STK` 的 SPY/QQQ，`root` 同 `symbol`、`multiplier=1`、`deliverable=1 SPY` 或 `1 QQQ`，`expiry` 和 `strike` 留空，`feed=SIP`。期权为 `right=P,root=QQQ,symbol=QQQ,multiplier=100,currency=USD,deliverable=100 QQQ,feed=OPRA`，只输入到期前的标准合约，数量用合约张数。股票数量用股数，不使用手数。`data_mode=historical` 或 `real_time`，延迟行情拒绝。每日两只股票必须有收盘前报价，实际买入或建仓时还需要开盘报价。每个需要核价的精确合约及持仓日均需双腿报价；历史快照中的零买价不能假设可卖。单笔快照并不体现排队、深度变化或组合撮合。
- 可选 `flows.csv`：`date,amount`，每笔为当日外部净入金（目前仅支持非负入金），日期必须为回放内交易日。`--flows` 替代固定月供，`--initial 0` 可按全部可用现金分批投入。旧研究可用默认 100,000 初始开盘投资与 1,000 月供。两组策略使用完全相同资金流。

历史期权应从 [Cboe Option Quote Intervals](https://datashop.cboe.com/option-quote-intervals) 或同等有授权的 OPRA 历史数据取得（官方页面提供自 2012 年起的历史产品，完整数据是付费产品）。股票应获取同时含买卖价和双边数量的 SIP 数据，普通 EOD 收盘文件不足以满足。实盘对应 [IBKR OPRA / 美股行情权限](https://www.interactivebrokers.com/docs/market-data/requirements) 和 [Cboe VIX/VXN](https://www.cboe.com/tradable-products/vix/vix-historical-data)。IBKR API [不提供已到期期权的历史数据](https://www.interactivebrokers.com/docs/tws-api/doc/md/market-data-limitations)，无法靠该 API 补齐旧研究全时期。完整历史授权、逐笔来源核验及实际成交记录仍待取得。

## 运行与核验

从仓库根目录执行以下命令，费用数字和时间窗口仅作命令示例，须替换为实际账户费用和已覆盖的完整月份。若缺任何必需输入，比较不生成收益结果。输出目录必须是新的。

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

`summary.json` 包含两组策略的相同区间、输入 SHA-256、数据声明来源、费用与结果；两个 `*_daily.csv` 和 `*_trades.csv` 保存每日状态和期权开平仓。`--synthetic` 将合成试验明确标记，不能作为历史收益证据。测试含相同报价及账户条件下回放与复核的开仓金额/张数一致、缺报价无结果、持仓报价中断、延迟/非标准合约、时点和节假日、预算及流动性约束。

IBKR 盘前现金及仓位核对后，在同一收盘前时点取得实时 SIP/OPRA 快照并复核。下列是假设的账户数据，附加 `--live` 后仅接受 60 秒内标记为实时的快照；未启用该标志时可诊断历史快照。`--state` 由成交账本确认，`flat_armed` 表示本轮未开过仓，`flat_used` 表示本轮已用完一次资格，`active` 需要同时提供 `--expiry --upper --lower --contracts`。预算余额按已成交费用计算，不随期权盈利恢复。

```sh
python3.12 "$study/quote_replay.py" --daily raw/aligned/daily.csv \
  --calendar raw/aligned/calendar.csv --quotes raw/aligned/quotes.csv \
  --option-fee 0.65 --stock-fee-per-share 0.005 --stock-minimum 1 \
  review --live --session 2025-03-03 --cash 1000 --spy-shares 150 \
  --qqq-shares 150 --remaining-budget 1100 --state flat_armed
```

示例日期需替换为当前交易日。输出的开平仓复核是报价参考，尚需在 IBKR 组合限价订单上校验实际权利金、费用及购买力，交易发生后保存成交回执并更新状态。若券商实际成交与参考不同，以实际账本为准。`review` 不代替每日 ETF 批次执行账本。

## 仍需验证

- 历史逐合约行情与股票报价必须实际到位，使用相同日线和资金流完成整段回放。原模型误差、交易时点变化、买卖价差和实际佣金需要与定投做同窗对照。
- 回放仍以总回报等价单位模拟股票分红再投资、支持小数股，并以同步报价假设可成交。实际分红支付时间、税、部分成交、组合成交概率、公司行动、指派、保证金及强制平仓需要券商账户记录验证。60 秒数据校验检查输入快照的时间标签与实时状态，不能认证行情提供方或交易所原始时间戳。
- 这套对冲只保护部分名义金额且收益封顶，模型风险、两指数相关性变化、极端跳空和系统性市场回撤仍然存在。
