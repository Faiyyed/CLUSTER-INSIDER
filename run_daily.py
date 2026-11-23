"""The whole radar in one run: new SEC filings -> clusters -> Telegram alerts.

Run by hand:   python run_daily.py
Runs automatically every morning once scheduled (see Step 9B).
"""
import datetime as dt
import sys
import traceback

from backfill import weekdays
from load_day import load_day
from radar.alerts import send_new_alerts, send_telegram
from radar.clusters import find_clusters, save_clusters


def main():
    print(f"\n===== Daily run {dt.datetime.now():%Y-%m-%d %H:%M} =====")

    # 1. Load the last few weekdays. Already-saved filings are skipped, so this is
    #    quick, and it catches up automatically if the Mac was off for a few days.
    today = dt.date.today()
    for day in weekdays(today - dt.timedelta(days=6), today):
        try:
            load_day(day)
        except Exception as e:  # one bad day shouldn't stop the run
            print(f"!! {day} failed: {e}")

    # 2. Re-detect clusters (new ones are added, growing ones are updated)
    clusters = find_clusters(lookback_days=120)
    save_clusters(clusters)
    print(f"{len(clusters)} clusters in the last 120 days.")

    # 3. Message any new, recent, good-scoring clusters
    sent = send_new_alerts()
    print(f"Sent {sent} alert(s).")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        try:  # tell you on your phone if the whole run broke
            send_telegram("⚠️ Insider Radar daily run failed. Check logs/run_daily.log on your Mac.")
        except Exception:
            pass
        sys.exit(1)

        