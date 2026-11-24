"""Backtest: how did each cluster's stock do after the buying became public,
compared with the S&P 500 (SPY) over the same days?"""
import datetime as dt
import time

import pandas as pd
import yfinance as yf
from sqlalchemy import text

from radar.clusters import NO_TICKER
from radar.load import engine

HORIZONS = [30, 90, 180]  # calendar days after entry
BENCHMARK = "SPY"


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


def returns_for(closes, spy, entry_after):
    """Buy at the close of the first trading day AFTER the info was public;
    measure the return at each horizon, and SPY's over exactly the same days."""
    entry_day, entry_px = first_close_after(closes, entry_after, strictly_after=True)
    row = {"entry_date": entry_day, "entry_price": entry_px}
    if entry_day is None:
        return row
    _, spy_entry = first_close_after(spy, entry_day)
    for h in HORIZONS:
        target = entry_day + pd.Timedelta(days=h)
        exit_day, exit_px = first_close_after(closes, target)
        spy_exit_day, spy_exit = first_close_after(spy, target)
        if exit_day is None or spy_exit_day is None or spy_entry is None:
            row[f"ret_{h}"] = row[f"spy_{h}"] = None  # not enough time has passed yet
        else:
            row[f"ret_{h}"] = exit_px / entry_px - 1
            row[f"spy_{h}"] = spy_exit / spy_entry - 1
    return row


def run_backtest(pause=0.5):
    clusters = clusters_to_test()
    if clusters.empty:
        return pd.DataFrame()
    start = (clusters["window_start"].min() - pd.Timedelta(days=10)).date()
    end = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    spy = fetch_closes(BENCHMARK, start, end)
    if spy.empty:
        raise RuntimeError("Could not download SPY prices from Yahoo Finance.")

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
                row.update(returns_for(closes, spy, entry_after))
        results.append(row)
        if i % 10 == 0:
            print(f"  ...{i}/{len(clusters)} clusters priced")

    df = pd.DataFrame(results)
    for col in ["entry_date", "entry_price"] + [f"{k}_{h}" for h in HORIZONS for k in ("ret", "spy")]:
        if col not in df:
            df[col] = None
    df["entry_date"] = pd.to_datetime(df["entry_date"]).dt.date
    return df


def save_returns(df):
    cols = ["issuer_cik", "window_start", "symbol", "last_filed", "entry_date", "entry_price",
            "ret_30", "spy_30", "ret_90", "spy_90", "ret_180", "spy_180"]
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
    df = pd.read_sql(text("""
        SELECT c.ticker, c.window_start, c.window_end, c.n_insiders, c.score::float AS score,
               COALESCE(c.flag, '') AS flag, r.entry_date, r.entry_price::float AS entry_price,
               r.ret_30::float AS ret_30, r.spy_30::float AS spy_30,
               r.ret_90::float AS ret_90, r.spy_90::float AS spy_90,
               r.ret_180::float AS ret_180, r.spy_180::float AS spy_180
        FROM clusters c
        JOIN cluster_returns r ON r.issuer_cik = c.issuer_cik AND r.window_start = c.window_start
    """), engine)
    for h in HORIZONS:
        df[f"excess_{h}"] = df[f"ret_{h}"] - df[f"spy_{h}"]
    df["bucket"] = pd.cut(df["score"], [0, 60, 80, 101], right=False,
                          labels=["score < 60", "score 60-79", "score 80+"])
    df["group"] = df["flag"].map(lambda f: "likely IPO/offering" if f.startswith("possible") else "")
    df.loc[df["group"] == "", "group"] = df["bucket"].astype(str)
    return df


def summary(df, horizon):
    """Per group: how many clusters have a result, average/median return vs SPY, % that beat SPY."""
    col = f"excess_{horizon}"
    measured = df.dropna(subset=[col])
    if measured.empty:
        return pd.DataFrame()
    def stats(g):
        return pd.Series({
            "clusters": len(g),
            "avg_return": g[f"ret_{horizon}"].mean(),
            "avg_spy": g[f"spy_{horizon}"].mean(),
            "avg_excess": g[col].mean(),
            "median_excess": g[col].median(),
            "beat_spy": (g[col] > 0).mean(),
        })
    groups = measured.groupby("group", observed=True).apply(stats, include_groups=False)
    others = measured[measured["group"] != "likely IPO/offering"]
    if len(others):
        groups.loc["all except IPOs"] = stats(others)
    return groups.reset_index().rename(columns={"index": "group"})

