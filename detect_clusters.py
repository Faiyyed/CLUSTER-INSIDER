"""Find insider cluster buys in the database, print them, and save them.

Usage:
    python detect_clusters.py          # look at the last 120 days
    python detect_clusters.py 30       # look at the last 30 days
"""
import sys

import pandas as pd

from radar.clusters import find_clusters, save_clusters


def main():
    lookback = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    clusters = find_clusters(lookback_days=lookback)

    if clusters.empty:
        print(f"No clusters in the last {lookback} days.")
        return

    pd.set_option("display.width", 220)
    pd.set_option("display.max_colwidth", 60)
    show = clusters.copy()
    show["total_value"] = show["total_value"].map(lambda v: f"${v:,.0f}")
    print(f"{len(clusters)} clusters in the last {lookback} days (best first):\n")
    print(show[["ticker", "company_name", "window_start", "window_end",
                "n_insiders", "total_value", "score", "flag"]].to_string(index=False))
    print("\nWho bought in the top 3:")
    for c in clusters.head(3).itertuples():
        print(f"  {c.ticker}: {c.insiders}")

    save_clusters(clusters)
    print(f"\nSaved {len(clusters)} clusters to the database.")


if __name__ == "__main__":
    main()

