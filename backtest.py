"""Measure how stocks did after each cluster, vs large caps (SPY) and small caps (IWM).

Usage:  python backtest.py
"""
import pandas as pd

from radar.backtest import BENCH_NAMES, HORIZONS, load_results, run_backtest, save_returns, summary

print("Downloading prices from Yahoo Finance ...")
results = run_backtest()
save_returns(results)
priced = results["entry_date"].notna().sum()
print(f"Priced {priced} of {len(results)} clusters.\n")

pd.set_option("display.width", 220)
df = load_results()
for h in HORIZONS:
    for bench in ["iwm", "spy"]:
        table = summary(df, h, bench)
        print(f"===== {h} days, vs {BENCH_NAMES[bench]} =====")
        if table.empty:
            print("No results yet: not enough time has passed since these clusters.\n")
            continue
        show = pd.DataFrame({
            "group": table["group"],
            "clusters": table["clusters"].astype(int),
            "avg vs market": table["avg_excess"].map("{:+.1%}".format),
            "95% range": ["–" if pd.isna(lo) else f"{lo:+.1%} to {hi:+.1%}"
                          for lo, hi in zip(table["ci_low"], table["ci_high"])],
            "median": table["median_excess"].map("{:+.1%}".format),
            "beat %": table["beat"].map("{:.0%}".format),
            "verdict": table["verdict"],
        })
        print(show.to_string(index=False), "\n")

print("'could be luck' = the 95% range includes zero: the difference is within the noise.")
print("Clusters overlap in time, so the true uncertainty is somewhat WIDER than shown.")
print("This prints about 30 comparisons: expect one or two 'likely real' rows by pure chance.")
print("Trust a result only if it holds across horizons AND benchmarks.")

