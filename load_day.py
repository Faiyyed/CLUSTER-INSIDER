"""Fetch one day of Form 4 filings and SAVE the insider buys into PostgreSQL.

Usage:
    python load_day.py                 # recent weekday, first 150 filings (quick test)
    python load_day.py 2026-11-18      # a specific day, first 150 filings
    python load_day.py 2026-11-18 all  # every filing that day (a few minutes)
"""
import datetime as dt
import sys

import requests

from radar.edgar import accession_from_url, download_form4_xml, form4_urls_for_day
from radar.load import count_buys, save, seen_accessions
from radar.parser import issuer_cik_of, parse_form4


def recent_weekday():
    day = dt.date.today() - dt.timedelta(days=2)
    while day.weekday() >= 5:
        day -= dt.timedelta(days=1)
    return day


def load_day(day, limit=None):
    print(f"Fetching Form 4 index for {day} ...")
    try:
        urls = form4_urls_for_day(day)
    except requests.HTTPError as e:
        if e.response is not None and e.response.status_code == 404:
            print("No index for that day (weekend, holiday, or not published yet).")
            return
        raise

    if limit:
        urls = urls[:limit]
    seen = seen_accessions()
    new_urls = [u for u in urls if accession_from_url(u) not in seen]
    print(f"{len(urls)} filings, {len(urls) - len(new_urls)} already in the database, "
          f"{len(new_urls)} to download.")

    before = count_buys()
    filings, rows = [], []
    for i, url in enumerate(new_urls, start=1):
        xml = download_form4_xml(url)
        if xml:
            accession = accession_from_url(url)
            issuer = issuer_cik_of(xml)
            if issuer:
                filings.append({"accession_no": accession, "issuer_cik": issuer,
                                "filed_at": day, "xml_url": url})
                rows.extend(parse_form4(xml, accession))
        if i % 25 == 0:
            print(f"  ...{i}/{len(new_urls)} filings read")

    save(filings, rows)
    after = count_buys()
    print(f"\nSaved {len(filings)} filings. Buys in database: {before} -> {after} (+{after - before}).")


if __name__ == "__main__":
    day = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else recent_weekday()
    limit = None if (len(sys.argv) > 2 and sys.argv[2] == "all") else 150
    load_day(day, limit)

    