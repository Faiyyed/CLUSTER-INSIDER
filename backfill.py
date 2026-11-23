"""Load many days of Form 4 filings into the database (newest day first).

Usage:
    python backfill.py 2026-11-10 2026-11-14   # every weekday between two dates
    python backfill.py 90                      # the last 90 days

Safe to stop (Ctrl+C) and rerun: filings already saved are skipped.
"""
import datetime as dt
import sys
import time

from load_day import load_day


def weekdays(start, end):
    day = start
    while day <= end:
        if day.weekday() < 5:  # Monday-Friday only; EDGAR has no weekend index
            yield day
        day += dt.timedelta(days=1)


def main():
    if len(sys.argv) == 2:
        end = dt.date.today() - dt.timedelta(days=1)
        start = end - dt.timedelta(days=int(sys.argv[1]))
    elif len(sys.argv) == 3:
        start = dt.date.fromisoformat(sys.argv[1])
        end = dt.date.fromisoformat(sys.argv[2])
    else:
        print(__doc__)
        return

    days = sorted(weekdays(start, end), reverse=True)  # newest first
    print(f"Backfilling {len(days)} weekdays from {start} to {end}.\n")

    failed = []
    started = time.time()
    for n, day in enumerate(days, start=1):
        print(f"===== Day {n}/{len(days)}: {day} =====")
        try:
            load_day(day)
        except Exception as e:  # one bad day (network blip) shouldn't stop the whole run
            print(f"!! {day} failed: {e}")
            failed.append(day)
        minutes = (time.time() - started) / 60
        print(f"   {minutes:.0f} min elapsed, about {minutes / n * (len(days) - n):.0f} min left\n")

    print("Backfill finished.")
    if failed:
        print("These days failed. Run the same command again to retry them:")
        for day in failed:
            print("  ", day)


if __name__ == "__main__":
    main()

    