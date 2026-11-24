"""Measure how stocks did after each cluster, vs the S&P 500.

Usage:  python backtest.py
"""
import pandas as pd

from radar.backtest import HORIZONS, load_results, run_backtest, save_returns, summary

print("Downloading prices from Yahoo Finance ...")
results = run_backtest()
save_returns(results)
priced = results["entry_date"].notna().sum()
print(f"Priced {priced} of {len(results)} clusters.\n")

pd.set_option("display.width", 200)
df = load_results()
for h in HORIZONS:
    table = summary(df, h)
    print(f"===== {h} days after the buying became public =====")
    if table.empty:
        print("No results yet: not enough time has passed since these clusters.\n")
        continue
    show = table.copy()
    for c in ["avg_return", "avg_spy", "avg_excess", "median_excess", "beat_spy"]:
        show[c] = show[c].map(lambda v: f"{v:+.1%}" if c != "beat_spy" else f"{v:.0%}")
    show["clusters"] = show["clusters"].astype(int)
    print(show.to_string(index=False), "\n")

print("Small samples are noisy: treat this as a first look, not proof.")

