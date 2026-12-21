# 复算说明

[English](REPRODUCE.en.md) · **简体中文**

公开包包括原始研究报告、Python 脚本、派生结果、图表和原始输入的 SHA-256 指纹。数据提供方的原始行情、指数点位表及因子文件须从上游获取，放在本地 `raw/`。冻结后的上游数据可能修订历史值。用输入指纹判断两次计算是否使用同一快照。

## 标普与纳指各半的对冲实验

在仓库根目录运行。首条核验只需 Python 3.12 标准库和已发布的表格。完整实验另需 pandas、NumPy、SciPy 与[本地 12 份市场输入](finance/research/spy-qqq-hedge/README.md)。数据目录由 `HEDGE_INPUTS` 指定，默认使用 `raw/spy-qqq-hedge`。无需券商凭据，不创建定时任务。

```sh
study=finance/research/spy-qqq-hedge
python3.12 "$study/verify.py"
python3.12 "$study/study.py" --output /tmp/spy-qqq-replay
python3.12 "$study/verify.py" --compare /tmp/spy-qqq-replay
```

新增的[统一实际报价路径](finance/research/spy-qqq-hedge/EXECUTION.md)另需 SIP、OPRA 报价、统一日线和交易日历。先运行合成数据测试，真实数据完整后按链接中的命令完成定投对照与券商下单前复核。

```sh
python3.12 -m unittest discover -s "$study" -p test_quote_replay.py
```

## 环境

在仓库根目录使用 Python 3.12。归因用 NumPy 和 SciPy，CAPE 工作簿用 xlrd，重新制图用 Matplotlib。其他计算使用 Python 标准库。以下为本地验证的版本。

```sh
python3.12 -m pip install numpy==2.5.1 scipy==1.18.0 xlrd==2.0.2 matplotlib==3.11.1
```

## 获取输入和运行

```sh
study=finance/research/long-term-index-portfolios
etf=raw/long-term-index-portfolios-2026-11-30
history=raw/long-horizon-index-portfolios-2026-11-30
attribution=raw/long-term-index-attribution
mkdir -p "$etf" "$history" "$attribution"
python3.12 "$study/backtest.py" --cache "$etf" --output /tmp/etf-comparison.json
python3.12 "$study/horizon_study.py" --cache "$history" --output /tmp/long-horizons.json
python3.12 "$study/factor_study.py" --factor-dir "$history" --download --etf-dir "$etf" --market-dir "$history" --cap 2026-11 --output /tmp/academic-portfolios.json
python3.12 "$study/style_sleeve.py" --cache "$etf" --output /tmp/style-sleeve.json
python3.12 "$study/style_proxy.py" --factor-dir "$history" --spy "$history/SPY.json" --output /tmp/style-proxy.json
python3.12 "$study/rebound_study.py" --etf "$etf" --history "$history" --output /tmp/rebounds.json
python3.12 "$study/us_core.py" --cache raw/us-core-2026-11-30 --output /tmp/us-core.json
```

全球宽基的 Yahoo 与 MSCI 下载命令随研究附上。各项比较在自己的样本内使用共同日历，并将缺失或版本差异记在各自结果中。[全球宽基数据入口](finance/research/long-term-index-portfolios/global-core-zh.md#复现)

因子归因复用三只 ETF 的日频复权文件，再下载 French 数据库的五因子与动量文件。

```sh
cp "$etf"/VOO.json "$etf"/SCHD.json "$etf"/SPMO.json "$attribution"/
french=https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp
for file in F-F_Research_Data_5_Factors_2x3_CSV.zip F-F_Momentum_Factor_CSV.zip; do
  curl -fLsS "$french/$file" -o "$attribution/$file" || break
done
python3.12 "$study/attribution.py" --price-dir "$attribution" --factor-dir "$attribution" --output /tmp/attribution.json
```

CAPE 使用 Shiller 官网的 `ie_data.xls`。保存为 `raw/shiller.xls` 后运行脚本。研究原快照的完整月份止于 2026 年 9 月。[Shiller 官方下载](https://shillerdata.com/) · [CAPE 口径](finance/research/long-term-index-portfolios/cape-zh.md)

```sh
python3.12 "$study/cape_study.py" --xls raw/shiller.xls --output /tmp/cape.json
```
