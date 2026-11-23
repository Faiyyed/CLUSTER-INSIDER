"""Find insider cluster buys: several officers/directors of one company buying
their own stock on the open market within a short window."""
import math
import pandas as pd
from sqlalchemy import text

from radar.load import engine

# Issuers with these "tickers" have no public stock (private funds, non-traded REITs...)
NO_TICKER = {"", "NONE", "N/A", "NA", "-", "NULL"}
TOP_ROLES = r"\b(?:CEO|CFO|Chief Executive|Chief Financial)\b"


def load_buys(lookback_days):
    """Open-market buys by officers/directors (not pre-planned 10b5-1 trades)."""
    df = pd.read_sql(
        text("""
            SELECT issuer_cik, ticker, company_name, insider_cik, insider_name,
                   officer_title, is_officer, is_director, trans_date, price, value
            FROM transactions
            WHERE trans_code = 'P'
              AND (is_officer OR is_director)
              AND NOT COALESCE(is_10b5_1, FALSE)
              AND trans_date >= CURRENT_DATE - :days
        """),
        engine,
        params={"days": lookback_days},
        parse_dates=["trans_date"],
    )
    df["value"] = df["value"].astype(float)
    df["price"] = df["price"].astype(float)
    tickers = df["ticker"].fillna("").str.strip().str.upper()
    is_fund = df["company_name"].fillna("").str.contains(r"\bFUND\b", case=False, regex=True)
    return df[~tickers.isin(NO_TICKER) & ~is_fund]


def daily_buys(df, min_value):
    """One row per insider per company per day (several small lots on one day count
    as one buy), keeping only buys worth at least `min_value` dollars."""
    daily = (
        df.groupby(["issuer_cik", "insider_cik", "trans_date"], as_index=False)
          .agg(ticker=("ticker", "first"), company_name=("company_name", "first"),
               insider_name=("insider_name", "first"), officer_title=("officer_title", "first"),
               value=("value", "sum"), price_min=("price", "min"), price_max=("price", "max"))
    )
    return daily[daily["value"] >= min_value]


def score(members):
    """0-100 score with diminishing returns:
       insiders  8 pts each, max 6 counted   (max 48)
       CEO/CFO  12 pts each, max 2 counted   (max 24)
       dollars  log scale: $100k=10, $1M=20, ~$6M+=28  (max 28)"""
    insiders = members["insider_cik"].nunique()
    top = members.loc[
        members["officer_title"].fillna("").str.contains(TOP_ROLES, case=False, regex=True),
        "insider_cik",
    ].nunique()
    total = max(members["value"].sum(), 1)
    dollars = min(max((math.log10(total) - 4) * 10, 0), 28)
    return round(min(insiders, 6) * 8 + min(top, 2) * 12 + dollars, 1)


def clusters_for_company(g, window, min_insiders):
    """Scan one company's buys in date order. A cluster starts when `min_insiders`
    different people buy within `window`, and keeps growing while new buys
    arrive within `window` of the last one."""
    g = g.sort_values("trans_date")
    dates = list(g["trans_date"])
    found, i = [], 0
    while i < len(dates):
        start = dates[i]
        win = g[(g["trans_date"] >= start) & (g["trans_date"] <= start + window)]
        if win["insider_cik"].nunique() < min_insiders:
            i += 1
            continue
        end = win["trans_date"].max()
        while True:  # extend while buying continues
            more = g[(g["trans_date"] > end) & (g["trans_date"] <= end + window)]
            if more.empty:
                break
            end = more["trans_date"].max()
        found.append(g[(g["trans_date"] >= start) & (g["trans_date"] <= end)])
        i = sum(1 for d in dates if d <= end)  # continue after this cluster
    return found


def find_clusters(lookback_days=120, window_days=14, min_insiders=3, min_value=25_000):
    buys = daily_buys(load_buys(lookback_days), min_value)
    window = pd.Timedelta(days=window_days)

    rows = []
    for _, g in buys.groupby("issuer_cik"):
        for m in clusters_for_company(g, window, min_insiders):
            # Everyone buying on ONE day at ONE price usually means an IPO or private
            # share offering, not separate open-market decisions: flag it, halve the score.
            one_day = m["trans_date"].nunique() == 1
            one_price = m["price_max"].max() <= m["price_min"].min() * 1.001
            flag = "possible offering/IPO" if (one_day and one_price) else ""
            if not flag and m["insider_cik"].nunique() >= 10:
                flag = "many insiders: check for company program"
            s = score(m)
            rows.append({
                "issuer_cik": m["issuer_cik"].iloc[0],
                "ticker": m["ticker"].iloc[0],
                "company_name": m["company_name"].iloc[0],
                "window_start": m["trans_date"].min().date(),
                "window_end": m["trans_date"].max().date(),
                "n_insiders": int(m["insider_cik"].nunique()),
                "total_value": round(float(m["value"].sum()), 2),
                "score": round(s / 2, 1) if flag.startswith("possible") else s,
                "flag": flag,
                "insiders": ", ".join(sorted(m["insider_name"].dropna().unique())),
            })
    result = pd.DataFrame(rows)
    return result.sort_values("score", ascending=False) if not result.empty else result


def save_clusters(clusters):
    """Insert new clusters; update ones that grew. `alerted` is never reset, so a
    cluster that already triggered an alert won't alert again."""
    if clusters.empty:
        return
    cols = ["issuer_cik", "ticker", "window_start", "window_end",
            "n_insiders", "total_value", "score", "flag"]
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO clusters (issuer_cik, ticker, window_start, window_end,
                                  n_insiders, total_value, score, flag)
            VALUES (:issuer_cik, :ticker, :window_start, :window_end,
                    :n_insiders, :total_value, :score, :flag)
            ON CONFLICT (issuer_cik, window_start) DO UPDATE SET
                window_end  = EXCLUDED.window_end,
                n_insiders  = EXCLUDED.n_insiders,
                total_value = EXCLUDED.total_value,
                score       = EXCLUDED.score,
                flag        = EXCLUDED.flag
        """), clusters[cols].to_dict("records"))

