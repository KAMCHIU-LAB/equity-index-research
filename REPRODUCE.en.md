# Reproduce the equity index studies

**English** · [简体中文](REPRODUCE.md) · [Overview](README.en.md)

The repository includes reports, Python scripts, derived results, figures and SHA-256 fingerprints of the original inputs. Fetch vendor price, index and factor files separately. Keep them in a local `raw/` directory. A later download can contain revisions.

## SPY and QQQ hedge study

Run these commands from the repository root. The first check uses only Python 3.12 and the published tables. The full run also needs pandas, NumPy, SciPy and [the 12 local market inputs](finance/research/spy-qqq-hedge/README.en.md). The simulator reads `HEDGE_INPUTS`, defaulting to `raw/spy-qqq-hedge`. There are no broker credentials or scheduled tasks.

```sh
study=finance/research/spy-qqq-hedge
python3.12 "$study/verify.py"
python3.12 "$study/study.py" --output /tmp/spy-qqq-replay
python3.12 "$study/verify.py" --compare /tmp/spy-qqq-replay
```

The [aligned external-quote path](finance/research/spy-qqq-hedge/EXECUTION.en.md) requires SIP and OPRA quotes, a shared daily panel and an exchange calendar. Run the synthetic test suite first; the guide contains the paired comparison and broker pre-order review commands for complete external data.

```sh
python3.12 -m unittest discover -s "$study" -p test_quote_replay.py
```

## Environment

Run from the repository root with Python 3.12, preferably in a virtual environment. Attribution uses NumPy and SciPy, the CAPE workbook uses xlrd, and chart regeneration uses Matplotlib. The remaining calculations use the standard library. The versions recorded in the original reproduction guide are:

```sh
python3.12 -m pip install numpy==2.5.1 scipy==1.18.0 xlrd==2.0.2 matplotlib==3.11.1
```

## Compare portfolios and holding periods

Use these commands in sequence in the same shell so the cache variables persist. Inspect the JSON outputs and compare input fingerprints before comparing results with the published snapshot.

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

The global study aligns U.S. and global instruments to a common calendar within each sample. Its source report includes the Yahoo and MSCI download commands. [Global study and replay commands, Chinese](finance/research/long-term-index-portfolios/global-core-zh.md#复现)

## Factor attribution

Reuse the three adjusted-price files produced by the ETF study. Download the five-factor and momentum archives from the French Data Library, then run attribution.

```sh
cp "$etf"/VOO.json "$etf"/SCHD.json "$etf"/SPMO.json "$attribution"/
french=https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp
for file in F-F_Research_Data_5_Factors_2x3_CSV.zip F-F_Momentum_Factor_CSV.zip; do
  curl -fLsS "$french/$file" -o "$attribution/$file" || break
done
python3.12 "$study/attribution.py" --price-dir "$attribution" --factor-dir "$attribution" --output /tmp/attribution.json
```

## Valuation and real returns

Save the original Shiller workbook as `raw/shiller.xls`. The frozen study's last complete month is September 2026. [Shiller data](https://shillerdata.com/) · [Published CAPE results](finance/research/long-term-index-portfolios/cape-results.json)

```sh
python3.12 "$study/cape_study.py" --xls raw/shiller.xls --output /tmp/cape.json
```
