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


├── radar/
│   ├── edgar.py        # SEC access: rate limiting, retries, daily index, downloads
│   ├── parser.py       # Form 4 XML → transaction rows
│   ├── load.py         # pandas cleaning + PostgreSQL inserts
│   ├── clusters.py     # cluster detection, scoring, flags
│   ├── alerts.py       # Telegram alerts
│   └── backtest.py     # returns vs SPY / IWM, bootstrap confidence ranges
├── pages/
│   └── 2_Backtest.py   # dashboard page for backtest results
├── db/schema.sql       # tables: filings, transactions, clusters, cluster_returns
├── app.py              # Streamlit dashboard
├── backtest.py         # run the backtest and print results
├── run_daily.py        # the full pipeline (scheduled daily)


## Results: does following insider clusters beat the market?

I backtested every detected cluster over one year of filings (Nov 2025 – Nov 2026), as of Nov 25, 2026.

**Method**

- **Entry:** the close of the first trading day *after* the cluster's last Form 4 was published, the earliest an outsider could act. This avoids lookahead bias.
- **Holding periods:** 30, 90 and 180 calendar days.
- **Benchmarks:** the Russell 2000 (IWM), since most cluster stocks are small companies, and the S&P 500 (SPY), each measured over exactly the same days.
- **Uncertainty:** a bootstrapped 95% range for each average (5,000 resamples, no normal-distribution assumption). If the range includes 0%, the difference could be luck.
- **Data:** 321 clusters; 318 priced (3 failed because of ticker changes or delistings).

**All clusters except likely IPOs/offerings, vs small caps (IWM)**

| Holding period | Clusters | Avg vs market | 95% range | Median | Beat market |
|---|---|---|---|---|---|
| 30 days | 211 | +0.8% | −1.3% to +2.9% | −0.2% | 50% |
| 90 days | 180 | −0.8% | −4.9% to +3.6% | −2.1% | 48% |
| 180 days | 117 | +0.4% | −6.6% to +7.4% | −1.1% | 45% |

**Clusters flagged as likely IPO/offering allocations, vs small caps (IWM)**

| Holding period | Clusters | Avg vs market | 95% range | Median | Beat market |
|---|---|---|---|---|---|
| 30 days | 51 | +1.2% | −5.5% to +9.7% | −5.0% | 41% |
| 90 days | 42 | **−11.2%** | **−19.9% to −1.7%** | **−14.0%** | 31% |
| 180 days | 27 | −9.3% | −24.5% to +6.8% | −17.6% | 30% |

**Highest-scoring clusters (score 80+), vs small caps (IWM)**

| Holding period | Clusters | Avg vs market | 95% range | Median | Beat market |
|---|---|---|---|---|---|
| 30 days | 26 | −1.5% | −5.0% to +1.9% | −1.5% | 38% |
| 90 days | 23 | −7.2% | −16.5% to +1.3% | −6.6% | 39% |
| 180 days | 16 | +7.7% | −6.9% to +22.9% | +5.2% | 56% |

Results against the S&P 500 were nearly identical (for example −0.7% vs −0.8% at 90 days), so the choice of benchmark did not drive these conclusions.

**What I found**

1. **No overall edge.** As a group, clusters performed in line with the market at every holding period, with about half beating it. At 30 days the true effect is very likely between −1% and +3%, which trading costs on small stocks would probably erase.
2. **The IPO/offering flag is validated.** Flagged clusters underperformed by a median of 14% after 90 days, outside the noise against both benchmarks, and pointed the same way at 180 days (median −17.6%). This supports excluding them from alerts.
3. **The score does not predict returns.** Score 80+ clusters swung from −7% at 90 days to +8% at 180 days, all within the noise. The score is useful for deciding what to look at, not for ranking expected returns.

**Caveats**

- One year of data, one market environment.
- Clusters overlap in time, so they are not fully independent; true uncertainty is somewhat wider than shown.
- About 30 comparisons are made, so one or two can look significant by chance. The IPO finding is more credible because it holds across horizons and benchmarks and has a clear explanation, but it is evidence, not proof.
- No trading costs or slippage, and 3 stocks that could not be priced were dropped (slight survivorship bias).

![Backtest page](docs/backtest.png)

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
python backtest.py                  # returns after each cluster vs SPY and IWM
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
- **Ticker changes:** the ticker recorded at filing time can become outdated, so a few price lookups fail.

## Roadmap

- [x] Backtest: stock performance 30 / 90 / 180 days after a cluster
- [ ] Test stronger signals: first-time buyers, buys large relative to holdings, buying after a price drop
- [ ] 2–3 years of history via the SEC's bulk datasets, for narrower confidence ranges
- [ ] Cloud deployment (hosted Postgres, GitHub Actions, Streamlit Community Cloud)
- [ ] Unit tests for the parser and detector
- [ ] Bulk loading from the SEC's quarterly insider datasets

---

*Built with Python, pandas, PostgreSQL and Streamlit. Data from SEC EDGAR. This project is for research and education and is not investment advice.*