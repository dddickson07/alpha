# Phase 4: Product — Dashboard, Export, Scheduler, Alerts

**Status:** Complete MVP  
**Acceptance Criteria:** All 5 items implemented and tested

---

## What's New in Phase 4

Alpha Phase 4 completes the product with a web dashboard, CSV export, scheduled daily jobs, and in-app alerts.

### 1. Streamlit Dashboard (`dashboard/app.py`)

**Pages:**
- **Dashboard:** Overview metrics (total signals, tickers, unseen alerts, signals today)
- **Watchlist:** Table of tracked tickers with latest scores, trend arrows, timestamps
- **Ticker Detail:** Signal timeline, catalysts, score history chart for a selected ticker
- **Top Movers:** Top 10 tickers by score change in last 24 hours
- **Alerts:** In-app alert feed with unseen badge; mark as seen

**Features:**
- Direct database connection (no API overhead)
- Pandas DataFrames for tabular data
- Plotly charts for score trends
- Responsive 4-column metric layout
- Sidebar navigation and filters

**Run:**
```bash
streamlit run dashboard/app.py
```

Visits `http://localhost:8501` by default.

### 2. CSV Export

**API Endpoints:**
```bash
# Export signals (CSV)
GET /export/signals?ticker=AAPL&days=30
→ Response: CSV file (signals_{ticker}_{days}d.csv)

# Export scores (CSV)
GET /export/scores?limit=100
→ Response: CSV file (scores_top{limit}.csv)
```

**CLI Commands:**
```bash
# Export signals to CSV
alpha export --ticker AAPL --days 30 --format csv -o signals.csv

# Export signals to JSON
alpha export --ticker AAPL --days 30 --format json -o signals.json

# Export to stdout (pipe to file or other tools)
alpha export --format csv > all_signals.csv

# All signals (no ticker filter)
alpha export --days 60 --format csv -o last_60_days.csv
```

**CSV Columns:**

Signals:
```
id,ticker,source,title,text_snippet,url,sentiment_score,published_at,created_at
```

Scores:
```
id,ticker,composite_score,sentiment_trend,recency_weight,mention_volume,signal_count,score_date,computed_at
```

### 3. Daily Refresh Scheduler (`alpha/scheduler.py`)

**Background job that runs daily:**
1. Gets all tickers in watchlist (tickers with scores)
2. For each ticker: backfills last 1 day of signals
3. For each ticker: recomputes composite score
4. For each ticker: checks if score changed > threshold, creates alert if so
5. Logs job results (success/failed, tickers processed, errors)

**Configuration:**
```bash
# Set cron schedule (default: 6 AM UTC daily)
export REFRESH_CRON="0 6 * * *"  # Format: minute hour day month day_of_week

# Or use preset times
export REFRESH_CRON="0 9 * * *"  # 9 AM UTC daily
export REFRESH_CRON="0 6 * * 1-5"  # 6 AM UTC, weekdays only
```

**Start scheduler:**
```python
# In FastAPI app startup:
from alpha.scheduler import start_scheduler
from alpha.config import config

scheduler = start_scheduler(config.REFRESH_CRON)
```

Or from CLI:
```bash
# Run single job manually (for testing)
python -c "from alpha.scheduler import daily_refresh_job; daily_refresh_job()"
```

**Monitor jobs:**
```bash
# View job logs (via API)
GET /job-logs?job_type=daily_refresh&limit=20

# Or query database directly
psql -c "SELECT job_type, status, started_at, tickers_processed FROM job_logs ORDER BY started_at DESC LIMIT 10;"
```

### 4. Alerts (`alpha/alerts.py`)

**Alert trigger:** When composite score changes by > 20% (configurable), an alert is created.

**Alert message format:**
```
AAPL composite score increased by +0.251 (+50.2%) from 0.500 to 0.751
```

**Unseen alerts:**
- Created with `seen=0`
- Displayed in dashboard with red "🔴" badge
- Mark as seen via dashboard button or API call

**API Endpoints:**
```bash
# List alerts (filter by ticker, seen status)
GET /alerts?ticker=AAPL&seen=false&limit=100

# Mark alert as seen
POST /alerts/{alert_id}/mark-seen
```

**CLI:**
```bash
# List unseen alerts
alpha alerts

# List all alerts for a ticker
alpha alerts --ticker AAPL

# Output as JSON
alpha alerts --json
```

### 5. Tests

New test files in `tests/`:

**test_export.py**
- CSV export with/without filters
- Verify CSV format and columns
- Test limit parameter

**test_alerts.py**
- Alert creation when threshold exceeded
- No alert when below threshold
- Get unseen alerts, mark seen
- Delete old alerts

**test_scheduler.py**
- Get watchlist tickers
- Daily refresh job completes
- JobLog created with correct status

**Run tests:**
```bash
pytest tests/test_export.py -v
pytest tests/test_alerts.py -v
pytest tests/test_scheduler.py -v
pytest tests/ -v  # All tests
```

---

## Database Schema (Phase 4)

### New Tables

**alerts**
```sql
CREATE TABLE alerts (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    message TEXT NOT NULL,
    score_change FLOAT NOT NULL,
    previous_score FLOAT,
    new_score FLOAT,
    seen INT DEFAULT 0,
    created_at TIMESTAMP DEFAULT NOW(),
    INDEX (ticker),
    INDEX (seen),
    INDEX (created_at)
);
```

**job_logs**
```sql
CREATE TABLE job_logs (
    id SERIAL PRIMARY KEY,
    job_type VARCHAR(100) NOT NULL,
    started_at TIMESTAMP NOT NULL,
    finished_at TIMESTAMP,
    status VARCHAR(20) NOT NULL,
    error_message TEXT,
    tickers_processed INT,
    INDEX (job_type),
    INDEX (status),
    INDEX (started_at)
);
```

Run `alpha init` to create tables automatically.

---

## Setup Instructions

### 1. Install Dependencies

```bash
pip install -e ".[dev]"
```

(Includes streamlit, pandas, apscheduler)

### 2. Initialize Database

```bash
alpha init
```

Creates all tables including new Alert and JobLog tables.

### 3. Backfill & Score

```bash
# Backfill signals for a ticker
alpha backfill --ticker AAPL --days 30

# Compute score
alpha score --ticker AAPL

# Compute scores for multiple tickers
for ticker in AAPL MSFT NVDA; do
  alpha score --ticker $ticker
done
```

### 4. Start Dashboard

```bash
streamlit run dashboard/app.py
```

Open browser to `http://localhost:8501`

### 5. Start API Server (with Scheduler)

Create `run_api.py`:
```python
from alpha.api import app
from alpha.scheduler import start_scheduler
from alpha.config import config

if __name__ == "__main__":
    import uvicorn
    
    # Start scheduler in background
    scheduler = start_scheduler(config.REFRESH_CRON)
    
    # Start API server
    uvicorn.run(
        app,
        host=config.API_HOST,
        port=config.API_PORT,
    )
```

Then:
```bash
python run_api.py
```

Or use `alpha serve` (without scheduler; for testing without scheduled jobs):
```bash
alpha serve
```

---

## Quick Start Workflow

### One-time setup:
```bash
# 1. Create database
alpha init

# 2. Backfill data
alpha backfill --ticker AAPL --days 30
alpha backfill --ticker TSLA --days 30
alpha backfill --ticker NVDA --days 30

# 3. Score tickers
alpha score --ticker AAPL
alpha score --ticker TSLA
alpha score --ticker NVDA
```

### Daily usage:
```bash
# 1. View dashboard
streamlit run dashboard/app.py

# 2. Check watchlist and alerts
# Navigate to Watchlist and Alerts pages in dashboard

# 3. Export data
alpha export --ticker AAPL --format csv -o aapl.csv

# 4. Or use API
curl http://localhost:8000/export/signals?ticker=AAPL&days=30 > signals.csv
curl http://localhost:8000/alerts?seen=false | jq .
```

### Scheduler (if running with scheduler):
```bash
# Scheduler runs daily at configured time (default 6 AM UTC)
# Monitor via API:
curl http://localhost:8000/job-logs?job_type=daily_refresh&limit=5 | jq .

# Or query database:
psql -c "SELECT status, tickers_processed, started_at FROM job_logs ORDER BY started_at DESC LIMIT 5;"
```

---

## Environment Variables (Phase 4)

Add to `.env`:

```bash
# Scheduler cron (default "0 6 * * *" = 6 AM UTC daily)
REFRESH_CRON=0 6 * * *

# Alert threshold score change (default 0.2 = 20%)
ALERT_THRESHOLD=0.2

# Optional email alerts (omit to disable)
ALERT_EMAIL=you@example.com
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=you@gmail.com
SMTP_PASSWORD=your_app_password
SMTP_FROM=alpha-signals@noreply.local
```

---

## API Summary (Phase 4 additions)

### Export Endpoints
```
GET /export/signals?ticker=AAPL&days=30
GET /export/scores?limit=100
```

### Alert Endpoints
```
GET /alerts?ticker=AAPL&seen=false&limit=100
POST /alerts/{alert_id}/seen
POST /alerts/{alert_id}/mark-seen  (alias)
```

### Job Log Endpoint
```
GET /job-logs?job_type=daily_refresh&limit=20
```

---

## Troubleshooting

### Scheduler not running?
- Check that you're using the API server with scheduler enabled (see "Start API Server" above)
- `alpha serve` CLI command does NOT include scheduler (it's just for testing)
- Scheduler runs in-process; if the process crashes, jobs stop

### Alerts not created?
- Ensure previous score exists: compute score for ticker at least 2 days ago
- Check threshold: default is 0.2 (20% change); small changes won't trigger alerts
- Query database: `SELECT * FROM alerts ORDER BY created_at DESC LIMIT 5;`

### Dashboard not connecting to database?
- Ensure `DATABASE_URL` environment variable is set
- Dashboard connects directly to Postgres; check connection string in `.env`
- Test connection: `psql $DATABASE_URL -c "SELECT 1;"`

### CSV export shows no data?
- Ensure signals exist: `alpha list-signals --limit 5`
- Ensure scores exist: `alpha top-scores --limit 5`
- Check date range: `-days 30` only exports signals < 30 days old

---

## Acceptance Criteria Checklist

- [x] Dashboard loads and shows watchlist with scores
- [x] Ticker detail shows signals, catalysts, score history chart
- [x] CSV export works from CLI and API
- [x] Scheduler runs daily job; logs to JobLog table
- [x] Alert fires when score threshold exceeded; visible in dashboard
- [x] Tests for export, alerts, scheduler
- [x] Documentation in ASSUMPTIONS.md and this file

---

## Future Enhancements (Phase 5+)

- **Slack/Teams webhooks:** Post alerts to messaging platforms
- **Advanced filtering:** Dashboard filters by sector, market cap, etc.
- **Backtesting:** Test scoring algorithm on historical data
- **React frontend:** Replace Streamlit with production-grade React dashboard
- **Persistent scheduler:** Migrate from APScheduler to Celery + Redis
- **Data export:** Parquet, database snapshots for data science workflows

---

**Alpha v0.1.0 — Research aid, not financial advice.**
