"""Backtest: how did each cluster's stock do after the buying became public,
compared with the market over exactly the same days?

Two benchmarks: SPY (S&P 500, large companies) and IWM (Russell 2000, small
companies). Most cluster stocks are small, so IWM is usually the fairer test."""
import datetime as dt
import time

import numpy as np
import pandas as pd
import yfinance as yf
from sqlalchemy import text

from radar.clusters import NO_TICKER
from radar.load import engine

HORIZONS = [30, 90, 180]  # calendar days after entry
BENCHMARKS = {"spy": "SPY", "iwm": "IWM"}
BENCH_NAMES = {"spy": "S&P 500 (SPY)", "iwm": "small caps (IWM)"}


def yahoo_symbol(ticker):
    """'HEI, HEI.A' -> 'HEI'; 'BRK.B' -> 'BRK-B' (Yahoo uses dashes)."""
    first = (ticker or "").split(",")[0].strip().upper()
    return None if first in NO_TICKER else first.replace(".", "-")


def fetch_closes(symbol, start, end):
    """Daily closing prices (adjusted for splits and dividends) as a Series by date."""
    df = yf.download(symbol, start=start, end=end, auto_adjust=True, progress=False)
    if df is None or df.empty:
        return pd.Series(dtype=float)
    close = df["Close"]
    if isinstance(close, pd.DataFrame):  # newer yfinance: one column per symbol
        close = close.iloc[:, 0]
    close.index = pd.to_datetime(close.index).tz_localize(None)
    return close.dropna()


def first_close_after(closes, day, strictly_after=False):
    """(date, price) of the first trading day on/after `day`, or (None, None) if none yet."""
    day = pd.Timestamp(day)
    after = closes[closes.index > day] if strictly_after else closes[closes.index >= day]
    if after.empty:
        return None, None
    return after.index[0], float(after.iloc[0])


def clusters_to_test():
    """Every saved cluster + the date its LAST purchase filing became public."""
    return pd.read_sql(text("""
        SELECT c.issuer_cik, c.ticker, c.window_start, c.window_end,
               (SELECT MAX(f.filed_at)::date
                FROM transactions t JOIN filings f ON f.accession_no = t.accession_no
                WHERE t.issuer_cik = c.issuer_cik AND t.trans_code = 'P'
                  AND t.trans_date BETWEEN c.window_start AND c.window_end) AS last_filed
        FROM clusters c
    """), engine, parse_dates=["window_start", "window_end", "last_filed"])


def returns_for(closes, benches, entry_after):
    """Buy at the close of the first trading day AFTER the info was public;
    measure the return at each horizon, and each benchmark's over the same days."""
    entry_day, entry_px = first_close_after(closes, entry_after, strictly_after=True)
    row = {"entry_date": entry_day, "entry_price": entry_px}
    if entry_day is None:
        return row
    for h in HORIZONS:
        target = entry_day + pd.Timedelta(days=h)
        exit_day, exit_px = first_close_after(closes, target)
        row[f"ret_{h}"] = None if exit_day is None else exit_px / entry_px - 1
        for key, series in benches.items():
            _, b_entry = first_close_after(series, entry_day)
            b_exit_day, b_exit = first_close_after(series, target)
            ok = exit_day is not None and b_exit_day is not None and b_entry is not None
            row[f"{key}_{h}"] = b_exit / b_entry - 1 if ok else None
    return row


def run_backtest(pause=0.5):
    clusters = clusters_to_test()
    if clusters.empty:
        return pd.DataFrame()
    start = (clusters["window_start"].min() - pd.Timedelta(days=10)).date()
    end = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    benches = {}
    for key, symbol in BENCHMARKS.items():
        benches[key] = fetch_closes(symbol, start, end)
        if benches[key].empty:
            raise RuntimeError(f"Could not download {symbol} prices from Yahoo Finance.")
        time.sleep(pause)

    results, price_cache = [], {}
    for i, c in enumerate(clusters.itertuples(), start=1):
        symbol = yahoo_symbol(c.ticker)
        row = {"issuer_cik": c.issuer_cik, "window_start": c.window_start.date(), "symbol": symbol,
               "last_filed": c.last_filed.date() if pd.notna(c.last_filed) else None}
        if symbol:
            if symbol not in price_cache:
                price_cache[symbol] = fetch_closes(symbol, start, end)
                time.sleep(pause)  # be gentle with Yahoo
            closes = price_cache[symbol]
            entry_after = c.last_filed if pd.notna(c.last_filed) else c.window_end
            if not closes.empty:
                row.update(returns_for(closes, benches, entry_after))
        results.append(row)
        if i % 10 == 0:
            print(f"  ...{i}/{len(clusters)} clusters priced")

    df = pd.DataFrame(results)
    for col in RESULT_COLS:
        if col not in df:
            df[col] = None
    df["entry_date"] = pd.to_datetime(df["entry_date"]).dt.date
    return df


RESULT_COLS = (["entry_date", "entry_price"]
               + [f"{k}_{h}" for h in HORIZONS for k in ["ret", *BENCHMARKS]])


def save_returns(df):
    cols = ["issuer_cik", "window_start", "symbol", "last_filed", *RESULT_COLS]
    records = df[cols].astype(object).where(df[cols].notna(), None).to_dict("records")
    with engine.begin() as conn:
        conn.execute(text(f"""
            INSERT INTO cluster_returns ({", ".join(cols)}, computed_at)
            VALUES ({", ".join(":" + c for c in cols)}, NOW())
            ON CONFLICT (issuer_cik, window_start) DO UPDATE SET
                {", ".join(f"{c} = EXCLUDED.{c}" for c in cols[2:])}, computed_at = NOW()
        """), records)


def load_results():
    """Clusters joined with their measured returns (fractions, e.g. 0.05 = +5%)."""
    numbers = ", ".join(f"r.{c}::float AS {c}" for c in RESULT_COLS[1:])
    df = pd.read_sql(text(f"""
        SELECT c.ticker, c.window_start, c.window_end, c.n_insiders, c.score::float AS score,
               COALESCE(c.flag, '') AS flag, r.entry_date, {numbers}
        FROM clusters c
        JOIN cluster_returns r ON r.issuer_cik = c.issuer_cik AND r.window_start = c.window_start
    """), engine)
    for h in HORIZONS:
        for key in BENCHMARKS:
            df[f"excess_{key}_{h}"] = df[f"ret_{h}"] - df[f"{key}_{h}"]
    df["bucket"] = pd.cut(df["score"], [0, 60, 80, 101], right=False,
                          labels=["score < 60", "score 60-79", "score 80+"])
    df["group"] = df["flag"].map(lambda f: "likely IPO/offering" if f.startswith("possible") else "")
    df.loc[df["group"] == "", "group"] = df["bucket"].astype(str)
    return df


def bootstrap_ci(values, n_boot=5000, seed=0):
    """95% range for the AVERAGE: resample the clusters with replacement 5,000 times,
    take each resample's average, and keep the middle 95%. No normal-curve assumption,
    which matters because stock returns have a few huge winners."""
    values = np.asarray(values, dtype=float)
    if len(values) < 2:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)  # fixed seed: same answer every run
    means = rng.choice(values, size=(n_boot, len(values)), replace=True).mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return low, high


def verdict(low, high):
    if np.isnan(low):
        return "too few"
    if low > 0:
        return "beat (likely real)"
    if high < 0:
        return "lagged (likely real)"
    return "could be luck"


def summary(df, horizon, bench="iwm"):
    """Per group: clusters measured, average return vs the benchmark with a 95% range,
    median, % that beat it, and whether the difference is bigger than the noise."""
    col = f"excess_{bench}_{horizon}"
    measured = df.dropna(subset=[col])
    if measured.empty:
        return pd.DataFrame()

    def stats(g):
        low, high = bootstrap_ci(g[col])
        return pd.Series({
            "clusters": len(g),
            "avg_return": g[f"ret_{horizon}"].mean(),
            "avg_bench": g[f"{bench}_{horizon}"].mean(),
            "avg_excess": g[col].mean(),
            "ci_low": low,
            "ci_high": high,
            "median_excess": g[col].median(),
            "beat": (g[col] > 0).mean(),
            "verdict": verdict(low, high),
        })

    groups = measured.groupby("group", observed=True).apply(stats, include_groups=False)
    others = measured[measured["group"] != "likely IPO/offering"]
    if len(others):
        groups.loc["all except IPOs"] = stats(others)
    return groups.reset_index().rename(columns={"index": "group"})

