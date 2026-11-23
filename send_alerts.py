"""Send Telegram alerts for new clusters.

Usage:
    python send_alerts.py --dry-run   # show what WOULD be sent, send nothing
    python send_alerts.py             # send for real
    python send_alerts.py --test      # send one test message
"""
import sys

from radar.alerts import send_new_alerts, send_telegram

if "--test" in sys.argv:
    send_telegram("Hello from Insider Cluster Radar 📡 Alerts are working.")
    print("Test message sent. Check Telegram.")
elif "--dry-run" in sys.argv:
    n = send_new_alerts(dry_run=True)
    print(f"{n} alert(s) would be sent. Nothing was sent or marked.")
else:
    n = send_new_alerts()
    print(f"Sent {n} alert(s).")

    