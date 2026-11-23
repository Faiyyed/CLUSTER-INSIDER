# 📡 Insider Cluster Radar

**Get an alert when several executives at one company buy their own stock at the same time.**

When one insider buys stock, it can mean many things. When the CEO, the CFO and two directors all spend their own money on open-market purchases within the same two weeks, it is one of the strongest public signals of management confidence. This project watches every SEC Form 4 filing, detects these *cluster buys* automatically, scores them, and sends a Telegram alert.

![Dashboard](docs/dashboard.png)

---

## What it does

- **Collects** every Form 4 (insider trade report) from SEC EDGAR, daily
- **Parses** the XML and keeps only open-market purchases (transaction code `P`)
- **Stores** them in PostgreSQL with duplicate protection
- **Detects** clusters: 3+ different officers or directors buying within a rolling 14-day window
- **Scores** each cluster from 0 to 100 and flags likely false signals
- **Alerts** new high-scoring clusters to Telegram, never sending the same one twice
- **Visualizes** everything in a Streamlit dashboard with drill-down and links to the original filings

Example alert:

```
🚨 Insider cluster buy: DTI
Drilling Tools International Corp
6 insiders bought $718,585
Nov 09 – Nov 19, 2026
Score 91/100
```

---

## Architecture

```mermaid
flowchart LR
    SEC[(SEC EDGAR<br/>Form 4 filings)] -->|requests, rate-limited| FETCH[edgar.py<br/>fetch]
    FETCH -->|XML| PARSE[parser.py<br/>lxml]
    PARSE -->|rows| LOAD[load.py<br/>pandas cleaning]
    LOAD -->|insert, skip duplicates| DB[(PostgreSQL)]
    DB -->|recent buys| DETECT[clusters.py<br/>detection + scoring]
    DETECT -->|save / update| DB
    DB -->|new clusters| ALERT[alerts.py] -->|POST| TG[Telegram]
    DB -->|read only| APP[app.py<br/>Streamlit dashboard]
    CRON[launchd<br/>daily 7:15] -.runs.-> RUN[run_daily.py]
    RUN -.-> FETCH & DETECT & ALERT
```

The database is the only shared state: the daily job only writes to it and the dashboard only reads from it, so either can restart without affecting the other.

| Layer | Tool | Why |
|---|---|---|
| Data source | SEC EDGAR | The primary source every insider-trading site uses. Free and structured (XML). |
| Fetching | `requests` | Simple; the SEC's 10 requests/second limit makes async pointless. |
| Parsing | `lxml` | Fast, and tolerant of the occasional malformed filing. |
| Cleaning / analysis | `pandas` | Type fixing, filtering, grouping and rolling windows in a few lines. |
| Storage | PostgreSQL (Docker) | Unique keys make reruns safe; shared by the job and the dashboard. |
| Dashboard | Streamlit + Plotly | A full interactive web app in pure Python. |
| Alerts | Telegram Bot API | Free, instant, one HTTP request. |
| Scheduling | macOS launchd | Unlike cron, runs a missed job when the laptop wakes up. |

---

## How cluster detection works

1. **Filter:** open-market purchases (`P`) by **officers or directors** only. Skips pre-planned 10b5-1 trades, companies with no public ticker, and investment funds.
2. **Combine split orders:** one insider's buys at one company on one day count as a single buy, which must total at least **$25,000**.
3. **Scan each company** (by SEC CIK) in date order. A cluster starts when **3+ different insiders** buy within **14 days**, and keeps growing while new buys arrive within 14 days of the last one.
4. **Score (0–100)** with diminishing returns, so one huge board or one whale can't dominate:

   | Component | Points | Max |
   |---|---|---|
   | Each distinct insider (up to 6) | 8 | 48 |
   | Each CEO or CFO (up to 2) | 12 | 24 |
   | Dollars, log scale ($100k = 10, $1M = 20) | — | 28 |

5. **Flag likely false signals:**
   - **Possible IPO/offering:** everyone bought on one day at one price. Score is halved and no alert is sent.
   - **Many insiders:** 10+ buyers can indicate a company-run purchase program. Shown as a warning.

Alerts go out for clusters scoring **60+** with buying in the **last 7 days**.

---

## Project structure

```
├── radar/
│   ├── edgar.py        # SEC access: rate limiting, retries, daily index, downloads
│   ├── parser.py       # Form 4 XML → transaction rows
│   ├── load.py         # pandas cleaning + PostgreSQL inserts
│   ├── clusters.py     # cluster detection, scoring, flags
│   └── alerts.py       # Telegram alerts
├── db/schema.sql       # tables: filings, transactions, clusters
├── app.py              # Streamlit dashboard
├── run_daily.py        # the full pipeline (scheduled daily)
├── load_day.py         # load one day of filings
├── backfill.py         # load a date range of filings
├── detect_clusters.py  # run detection and print results
├── send_alerts.py      # send / preview / test alerts
├── explore_day.py      # inspect one day without saving
└── docker-compose.yml  # PostgreSQL
```

---

## Setup

**Requirements:** Python 3.11+, Docker Desktop, a Telegram account (for alerts).

```bash
git clone https://github.com/Faiyyed/CLUSTER-INSIDER.git
cd CLUSTER-INSIDER
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill it in:

```
SEC_USER_AGENT=InsiderRadar your_email@example.com
DB_URL=postgresql+psycopg2://radar:radar@localhost:5433/insider
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
```

The SEC requires a User-Agent with contact details. Create a Telegram bot with [@BotFather](https://t.me/BotFather).

Start the database (the schema loads automatically on first start):

```bash
docker compose up -d
```

## Usage

```bash
python backfill.py 90               # load the last 90 days (a few hours, once)
python detect_clusters.py           # find and save clusters
python send_alerts.py --dry-run     # preview alerts without sending
python send_alerts.py               # send alerts
streamlit run app.py                # dashboard at http://localhost:8501
python run_daily.py                 # everything above, for new data
```

To run daily on macOS, schedule `run_daily.py` with a launchd agent (output goes to `logs/run_daily.log`).

---

## Limitations

- **Not every cluster is a signal.** Executives sometimes buy together for optics, after a sell-off, or because of company programs. The flags catch common cases, not all of them.
- **Filings arrive up to 2 business days after the trade**, so alerts are never same-day.
- **Form 4/A amendments are skipped**, and only the first reporting owner on a multi-owner filing is recorded.
- **Runs on a laptop:** it catches up after sleep, but doesn't run while the machine is off.

## Roadmap

- [ ] Backtest: stock performance 30 / 90 / 180 days after a cluster
- [ ] Cloud deployment (hosted Postgres, GitHub Actions, Streamlit Community Cloud)
- [ ] Unit tests for the parser and detector
- [ ] Bulk loading from the SEC's quarterly insider datasets

---

*Built with Python, pandas, PostgreSQL and Streamlit. Data from SEC EDGAR. This project is for research and education and is not investment advice.*