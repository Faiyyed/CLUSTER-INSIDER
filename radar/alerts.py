"""Send Telegram messages for new insider clusters."""
import os

import pandas as pd
import requests
from dotenv import load_dotenv
from sqlalchemy import text

from radar.load import engine

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")


def send_telegram(message):
    """Send one message to your Telegram chat."""
    if not TOKEN or not CHAT_ID:
        raise RuntimeError("TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing from .env")
    response = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={"chat_id": CHAT_ID, "text": message, "disable_web_page_preview": True},
        timeout=20,
    )
    response.raise_for_status()


def pending_alerts(min_score, max_age_days):
    """Clusters not alerted yet, good enough, recent, and not a likely IPO/offering."""
    return pd.read_sql(text("""
        SELECT c.id, c.issuer_cik, c.ticker, co.company_name, c.window_start, c.window_end,
               c.n_insiders, c.total_value::float AS total_value, c.score::float AS score,
               COALESCE(c.flag, '') AS flag
        FROM clusters c
        LEFT JOIN LATERAL (
            SELECT company_name FROM transactions t
            WHERE t.issuer_cik = c.issuer_cik LIMIT 1
        ) co ON TRUE
        WHERE NOT c.alerted
          AND c.score >= :min_score
          AND c.window_end >= CURRENT_DATE - :max_age
          AND COALESCE(c.flag, '') NOT LIKE 'possible%%'
        ORDER BY c.score DESC
    """), engine, params={"min_score": min_score, "max_age": max_age_days})


def format_alert(c):
    lines = [
        f"🚨 Insider cluster buy: {c.ticker}",
        f"{c.company_name}",
        f"{c.n_insiders} insiders bought ${c.total_value:,.0f}",
        f"{c.window_start:%b %d} – {c.window_end:%b %d, %Y}",
        f"Score {c.score:.0f}/100",
    ]
    if c.flag:
        lines.append(f"⚠️ {c.flag}")
    lines.append(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={c.issuer_cik}&type=4")
    return "\n".join(lines)


def send_new_alerts(min_score=60, max_age_days=7, dry_run=False):
    """Message every pending cluster, then mark it alerted so it is never sent twice."""
    pending = pending_alerts(min_score, max_age_days)
    for c in pending.itertuples():
        message = format_alert(c)
        if dry_run:
            print(message, "\n")
            continue
        send_telegram(message)  # if this fails, the cluster stays un-alerted and is retried next run
        with engine.begin() as conn:
            conn.execute(text("UPDATE clusters SET alerted = TRUE WHERE id = :id"), {"id": c.id})
    return len(pending)

