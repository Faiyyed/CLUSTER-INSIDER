"""Fetch one day of Form 4 filings and print the insider BUYS.

Usage:
    python explore_day.py                 # recent weekday, first 150 filings
    python explore_day.py 2026-11-18      # a specific day
    python explore_day.py 2026-11-18 all  # every filing that day (slower)
"""
import datetime as dt
import sys

import pandas as pd
import requests

from radar.edgar import accession_from_url, download_form4_xml, form4_urls_for_day
from radar.parser import parse_form4


def recent_weekday():
    day = dt.date.today() - dt.timedelta(days=2)
    while day.weekday() >= 5:  # 5 = Saturday, 6 = Sunday
        day -= dt.timedelta(days=1)
    return day


def main():
    day = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else recent_weekday()
    limit = None if (len(sys.argv) > 2 and sys.argv[2] == "all") else 150

    print(f"Fetching Form 4 index for {day} ...")
    try:
        urls = form4_urls_for_day(day)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            print("No index for that day (weekend, holiday, or not published yet). Try another date.")
            return
        raise

    print(f"{len(urls)} Form 4 filings that day.")
    if limit:
        urls = urls[:limit]
        print(f"Checking the first {limit} (add 'all' to check every one).")

    rows = []
    for i, url in enumerate(urls, start=1):
        xml = download_form4_xml(url)
        if xml:
            for row in parse_form4(xml, accession_from_url(url)):
                row["url"] = url
                rows.append(row)
        if i % 25 == 0:
            print(f"  ...{i}/{len(urls)} filings read")

    df = pd.DataFrame(rows)
    if df.empty:
        print("No transactions found.")
        return

    print("\nTransactions by code (P = open-market buy, S = sale, A = award, M = option exercise):")
    print(df["trans_code"].value_counts().to_string())

    buys = df[df["trans_code"] == "P"].copy()
    buys["value"] = pd.to_numeric(buys["shares"], errors="coerce") * pd.to_numeric(buys["price"], errors="coerce")
    buys = buys.sort_values("value", ascending=False)

    pd.set_option("display.width", 200)
    pd.set_option("display.max_colwidth", 30)
    print(f"\n{len(buys)} open-market BUYS:")
    print(buys[["ticker", "insider_name", "officer_title", "trans_date", "shares", "price", "value"]].to_string(index=False))

    if not buys.empty:
        print("\nCheck the top one yourself on the SEC site:", buys.iloc[0]["url"])


if __name__ == "__main__":
    main()

    