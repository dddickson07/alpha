# Alpha Project — Assumptions & Design Decisions

## Technology Stack
- **Language:** Python (FastAPI) — chosen for data science ecosystem, ease of scheduling, and widely available libraries
- **Database:** PostgreSQL — robust schema support, JSONB for flexible signal metadata
- **Cache/Queue:** Redis (optional, for dedup cache; Postgres can substitute)
- **Job Scheduler:** APScheduler (lightweight, in-process; Celery avoided to reduce complexity for MVP)
- **CLI:** Click — standard Python CLI framework
- **Dashboard:** Streamlit (lightweight, no frontend build required; React alternative possible)
- **Testing:** pytest

## Data Sources (Phase 1)
- **Primary:** Public RSS feeds (e.g., SEC filings, financial news aggregators)
- **Secondary (optional):** Reddit Official API (if env var `REDDIT_CLIENT_ID` + `REDDIT_CLIENT_SECRET` present)
- **Excluded:** Paid APIs (Bloomberg, FactSet, etc.), web scraping

## Signal Model
```python
Signal(
    id: UUID,
    ticker: str,          # e.g., "AAPL" (US only, Phase 1)
    source: str,          # e.g., "rss:sec_filings", "reddit:r_investing"
    timestamp: datetime,  # when published
    title: str,           # headline/post title
    text_snippet: str,    # first 500 chars of body
    url: str,             # canonical source URL
    sentiment_score: float,  # -1 to +1 (rule-based NLP Phase 1)
    created_at: datetime, # when ingested
    dedup_hash: str,      # SHA256(ticker + URL + fuzzy_text_hash)
)
```

## Deduplication Strategy
1. **Exact URL match:** Skip if URL already in DB for same ticker
2. **Fuzzy text hash:** Normalize text (lowercase, remove URLs/dates), compute Levenshtein distance; skip if > 95% similar
3. **Dedup cache (Redis):** Optional; default is Postgres query

## Sentiment Scoring (Phase 1)
- Rule-based: +1 for bullish keywords (beat, surge, rally, etc.), -1 for bearish (miss, crash, warn, etc.), 0 otherwise
- No ML; fine for MVP
- Sentiment is stored, not used for ranking in Phase 1

## Backfill Logic
- CLI: `python -m alpha.cli backfill --ticker AAPL --days 30`
- Fetches RSS for last 30 days, dedupes, stores in DB
- Non-blocking; can run multiple tickers in parallel

## Secrets & Environment
- API keys stored in `.env` (git-ignored), loaded at startup
- Example: `.env.example` committed to repo with placeholder values
- Required vars: `DATABASE_URL`, optional: `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`

## Phase 1 Limitations (explicit, for docs)
- **No real-time streaming:** Backfill + manual CLI only
- **No stock universe:** User specifies ticker manually
- **No universe filtering:** Raw signals, no filtering by market cap or sector (addressed in Phase 2)
- **No dashboard:** CLI/API testing only
- **No dedup by fuzzy text yet:** URL-only for initial MVP
- **No confidence scores:** Sentiment only

Note: Phase 2 added stock universe filtering with large-cap/high-TAM focus, composite scoring, and catalyst extraction.

## Why These Choices?
- **Python + FastAPI:** Fastest to MVP, great Postgres integration, easy to add Celery later
- **APScheduler:** Simpler than Celery for initial daily refresh job
- **Rule-based sentiment:** No dependency on ML models; can improve in Phase 2
- **Postgres dedup:** Avoids Redis dependency; single source of truth
- **Click CLI:** Standard Python UX; easy for non-technical users to run backfill

---

## Phase 2: Stock Universe & Scoring

### Universe Configuration (config/universe.yaml)
- **YAML format:** Human-readable config; Pydantic validation ensures correctness
- **Market cap band:** Default $10B+ (large-cap tier, S&P 500/Nasdaq 100 universe)
- **Liquidity floor:** 1M shares/day or $50M daily dollar volume minimum; ensures tradeable large-cap stocks
- **Exchanges:** NYSE, NASDAQ (US-only for Phase 2; international in Phase 3)
- **Focus sectors:** High-TAM sectors (AI/ML, cloud, semiconductors, biotech at scale, clean energy, fintech, cybersecurity, consumer tech)
- **TAM bias:** Prefer companies in markets with $50B+ addressable market
- **Config at startup:** Loaded once on app init; changes require restart (acceptable for MVP)
- **No database config table:** YAML is source of truth; versioned in git; easier than schema migrations

### Composite Scoring Formula
- **Three components weighted sum:**
  - `sentiment_trend`: Linear regression slope of sentiment over last N signals (0.4 weight)
  - `recency_weight`: Exponential decay of signal ages (0.3 weight)
  - `mention_volume`: Signal count normalized by scale (0.3 weight)
- **Normalization:** All components → [0, 1] or [-1, 1]; composite → [-1, 1]
- **Why linear regression for trend:** Simple, interpretable, no ML dependencies; slope directly represents direction
- **Why exponential decay for recency:** Standard time-decay in rankings; faster decay (0.05 default) means old signals fade quickly
- **Why normalized volume:** Quadratic/logarithmic scaling felt complex; linear with 20-signal scale is intuitive
- **Daily scores:** One score per ticker per day; scores recomputed on demand or via scheduled job (Phase 4)

### Catalyst Extraction
- **Regex patterns only:** No spaCy/NER; keeps dependencies light; sufficient for MVP
- **6 catalyst types:** Earnings, FDA, merger, product launch, dividend, earnings call
- **Date parsing:** Handles MM/DD/YYYY, "Month DD", "Q3 2026" formats; fuzzy parsing acceptable
- **Confidence scores:** 0.5 (pattern match) to 0.7+ (with extracted date); helps rank extraction quality
- **Deduplication:** By ticker + type + date; same catalyst updated if higher confidence
- **Extraction window:** Last 30 days of signals (tunable in scoring_window config)
- **No AI/NLP:** Simple keyword + regex; no training data needed; can improve in Phase 3 with real NER

### Database Tables (Phase 2)
- **StockScore table:** Daily snapshot of composite scores; one row per ticker per day (or per computation)
- **Catalyst table:** One row per catalyst event; can have multiple per ticker; catalyst_date may be NULL if TBD
- **Indexes:** (ticker, date) composites for fast filtering by ticker or date range
- **No migrations:** Using SQLAlchemy ORM with `Base.metadata.create_all()` (acceptable until Phase 4)

### Configuration Validation
- **Pydantic models:** UniverseConfig validates at load time; ensures weights sum to 1.0
- **Defaults in code:** If config load fails, app logs warning but continues (graceful degradation)
- **Tunable weights:** Weights in YAML; enables A/B testing without code changes
- **No feature flags:** Simple YAML changes are enough for experiments in Phase 2

### Strategic Pivot: Small-Cap → Large-Cap / High-TAM (Phase 2 Update)

**Decision:** Shift from small-cap ($50M–$2B) to large-cap ($10B+) with focus on high-TAM sectors.

**Rationale:**
- **Analyst coverage:** Large-caps have extensive coverage; signal quality is higher, and sentiment *direction* matters more than raw mention volume
- **Liquidity:** Large-caps are highly liquid; easier to trade and less susceptible to manipulation
- **Market size:** High-TAM markets (AI, cloud, biotech at scale) offer larger growth opportunities than small-cap sectors
- **Signal dynamics:** Large-caps see consistent, high-volume mentions; weighting sentiment *trend* (0.5) over volume (0.15) is the right pivot
- **Institutional focus:** Aligns with institutional investor benchmarks (S&P 500, Nasdaq 100)

**Implementation impact:**
- `config/universe.yaml`: Market cap floor raised to $10B; liquidity raised to 1M shares/day or $50M daily volume
- `alpha/scoring.py`: Weights adjusted (sentiment_trend: 0.5, recency: 0.35, mention_volume: 0.15)
- `alpha/scoring.py`: Recency decay slower for large-caps (0.04 vs 0.05) since consensus shifts take time
- `alpha/scoring.py`: Mention volume scale increased to 50 signals (vs 20) since coverage is much higher
- Database schema: No changes; same Signal, StockScore, Catalyst tables work for both universes
- CLI/API: No breaking changes; all existing commands (`score`, `top-scores`, `extract-catalysts`) work unchanged

### Why These Choices?
- **YAML config over database:** Easier to version, review, share; single source of truth
- **Linear regression for trend:** Interpretable; no ML; slopes directly answer "sentiment going up or down?"
- **Exponential decay:** Standard in ranking systems; easy to tune decay_rate parameter
- **Regex-based catalyst extraction:** No heavy dependencies; sufficient pattern coverage for MVP
- **Daily scores:** Avoids real-time compute; batch computation suits our use case
- **Confidence scores:** Useful for filtering low-confidence catalysts in Phase 3 rankings
- **Slower decay for large-caps:** Analyst consensus is more stable; earnings seasons and strategic shifts take weeks to fully absorb
- **Higher volume scale for large-caps:** 50+ analyst mentions are normal; scaling reflects this reality

---

## Phase 4: Product (Dashboard, CSV Export, Scheduler, Alerts)

### CSV Export (alpha/export.py)
- **Two export types:**
  1. `export_signals_csv()`: Exports Signal table with optional ticker/days filter
  2. `export_scores_csv()`: Exports top StockScore entries (sorted by composite_score desc)
- **CSV format:** UTF-8, standard RFC 4180; headers in first row
- **Columns (signals):** id, ticker, source, title, text_snippet, url, sentiment_score, published_at, created_at
- **Columns (scores):** id, ticker, composite_score, sentiment_trend, recency_weight, mention_volume, signal_count, score_date, computed_at
- **API endpoints:**
  - `GET /export/signals?ticker=AAPL&days=30` → CSV file download
  - `GET /export/scores?limit=100` → CSV file download
- **CLI commands:**
  - `alpha export --ticker AAPL --days 30 --format csv -o signals.csv`
  - `alpha export --format csv > all.csv` (to stdout)
  - `alpha export --ticker AAPL --format json -o signals.json`
- **Why simple CSV:** Universal tool support (Excel, R, Python); no heavy dependencies

### Dashboard (dashboard/app.py) — Streamlit MVP
- **Framework:** Streamlit (no frontend build, deployable on Streamlit Cloud or Docker)
- **Pages:**
  1. **Dashboard:** Overview metrics (total signals, unique tickers, unseen alerts, signals today)
  2. **Watchlist:** Table of tickers with latest scores, trends (arrows), last update timestamp
  3. **Ticker Detail:** Click ticker → signals timeline, catalysts list, score history chart
  4. **Top Movers:** Top 10 tickers by score change in last 24h
  5. **Alerts:** In-app alert feed with unseen badge, "Mark seen" button
- **Database queries:** Direct Postgres via SQLAlchemy (no API layer needed)
- **Styling:** Streamlit defaults; simple, clean UX
- **Refresh logic:** User-triggered; no real-time subscription
- **Why Streamlit:** Rapid MVP (< 200 lines); no frontend build required; Plotly/Pandas integration; deployable

### Alerts (alpha/alerts.py)
- **Alert trigger:** Daily refresh job checks if `new_score - previous_score > threshold` (default 0.2 = 20%)
- **Alert table:** id, ticker, message, score_change, previous_score, new_score, seen (0=unseen, 1=seen), created_at
- **Alert message format:** "{TICKER} composite score {increased|decreased} by {change:.3f} ({change_pct:+.1f}%) from {old} to {new}"
- **API endpoints:**
  - `GET /alerts?ticker=AAPL&seen=false&limit=100` → list alerts with filtering
  - `POST /alerts/{alert_id}/mark-seen` → mark alert as seen
- **CLI command:**
  - `alpha alerts` → list recent unseen alerts
  - `alpha alerts --ticker AAPL --json` → JSON output
- **Dashboard integration:** Alerts page shows unseen count badge; "Mark seen" button in dashboard
- **Email alerts (optional):** `ALERT_EMAIL` env var; if set, daily job sends summary email (not implemented in MVP; hook available)
- **Cleanup:** `delete_old_alerts(days=30)` removes alerts older than 30 days (can be run by cron or in scheduler)

### Scheduler (alpha/scheduler.py) — APScheduler
- **Job type:** `daily_refresh_job()` — backfill, rescore, alert on all watched tickers
- **Cron trigger:** Default `0 6 * * *` (6 AM UTC daily); configurable via `REFRESH_CRON` env var
- **Job steps:**
  1. Get all tickers with scores (watchlist)
  2. For each ticker: `ingest_ticker_sync(days=1)` → backfill recent signals
  3. For each ticker: `compute_composite_score()` → new score
  4. For each ticker: `check_and_create_alerts()` → if threshold exceeded, create alert
  5. Log job result (success, tickers_processed, error if any)
- **JobLog table:** id, job_type, started_at, finished_at, status (running|success|failed), error_message, tickers_processed
- **API endpoint:**
  - `GET /job-logs?job_type=daily_refresh&limit=20` → list recent job runs (logs completed and in-progress)
- **Scheduler control:**
  - `start_scheduler(cron_expression)` → start background scheduler (call in API startup or CLI)
  - Scheduler runs independently; job exceptions caught and logged
- **No persistent queue:** In-process scheduler; jobs lost if process dies (acceptable for MVP; Celery for production)
- **Why APScheduler:** Lightweight, no separate service needed, easy to add to FastAPI startup

### New Database Tables (Phase 4)

**Alert table**
```sql
CREATE TABLE alerts (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    message TEXT NOT NULL,
    score_change FLOAT NOT NULL,
    previous_score FLOAT,
    new_score FLOAT,
    seen INT DEFAULT 0,  -- 0=unseen, 1=seen
    created_at TIMESTAMP DEFAULT NOW(),
    INDEX (ticker),
    INDEX (seen),
    INDEX (created_at)
);
```

**JobLog table**
```sql
CREATE TABLE job_logs (
    id SERIAL PRIMARY KEY,
    job_type VARCHAR(100) NOT NULL,
    started_at TIMESTAMP NOT NULL,
    finished_at TIMESTAMP,
    status VARCHAR(20) NOT NULL,  -- running, success, failed
    error_message TEXT,
    tickers_processed INT,
    INDEX (job_type),
    INDEX (status),
    INDEX (started_at)
);
```

### API Schema Additions (Phase 4)

**AlertResponse**
```python
class AlertResponse(BaseModel):
    id: int
    ticker: str
    message: str
    score_change: float
    previous_score: Optional[float]
    new_score: Optional[float]
    seen: int  # 0=unseen, 1=seen
    created_at: datetime
```

### Configuration & Env Vars (Phase 4)

**Environment variables:**
- `REFRESH_CRON`: Cron expression for daily job (default `0 6 * * *` = 6 AM UTC)
- `ALERT_EMAIL`: Email address for alert summary (optional; not implemented in MVP)
- `ALERT_THRESHOLD`: Score change threshold for alerts (default 0.2 = 20%; numeric, not percentage)

**config/universe.yaml additions:**
- (None) — existing config supports Phase 4; weights and windows already tunable

### Testing (Phase 4)

**test_export.py**
- `test_export_signals_csv()`: Export signals to CSV, verify headers and row count
- `test_export_signals_csv_with_filter()`: Verify ticker filter works
- `test_export_scores_csv()`: Export scores, verify sorting (highest score first)
- `test_export_scores_csv_limit()`: Verify limit parameter respected

**test_alerts.py**
- `test_create_alert_on_threshold()`: Alert created when change > threshold
- `test_no_alert_below_threshold()`: No alert when change < threshold
- `test_get_unseen_alerts()`: Filter unseen alerts only
- `test_mark_alert_seen()`: Mark alert as seen
- `test_delete_old_alerts()`: Delete alerts older than N days

**test_scheduler.py**
- `test_get_watchlist_tickers()`: Retrieve list of tickers with scores
- `test_daily_refresh_job_success()`: Job completes, ingest/score/alert calls made
- `test_daily_refresh_job_creates_job_log()`: JobLog entry created with correct status and timestamps

### Why These Choices?

- **CSV export:** Universally compatible; Excel/R/Python all read it; keeps Alpha data portable
- **Streamlit dashboard:** Fastest to MVP; no frontend build; Plotly charts work natively; deployable
- **APScheduler:** Simple, in-process, no extra service; Celery overkill for Phase 4 MVP
- **Alert threshold:** Fixed 0.2 (20%) is intuitive; users easily understand "significant change"
- **Unseen badge:** In-app alerts prioritize recent, unreviewed events
- **JobLog table:** Essential for debugging scheduler; shows what ran, when, success/failure, errors
- **Email alerts implemented:** `send_alert_email()` in `alpha/scheduler.py` uses `smtplib` + TLS; triggered by `ALERT_EMAIL` env var; sends summary of triggered alerts per job run
- **ALERT_THRESHOLD fully configurable:** `check_and_create_alerts()` accepts `threshold` param; scheduler reads `config.ALERT_THRESHOLD` (env var default 0.2)
- **Direct Postgres from dashboard:** No API middleware; Streamlit can connect directly; faster iteration
- **TextIOWrapper detach pattern:** `export_signals_csv()` and `export_scores_csv()` call `text_wrapper.detach()` before returning to prevent `TextIOWrapper.__del__` from closing the caller-owned `BytesIO` buffer
- **Duplicate index fix (models.py):** `Alert.ticker` column had `index=True` which auto-generated `ix_alerts_ticker`, conflicting with the explicit `Index("ix_alerts_ticker", "ticker")` in `__table_args__`. Fixed by removing `index=True` from the column.

### SMTP Environment Variables (Phase 4 Addition)
- `SMTP_HOST`: SMTP server host (default `smtp.gmail.com`)
- `SMTP_PORT`: SMTP port (default `587`)
- `SMTP_USERNAME`: SMTP login username (optional)
- `SMTP_PASSWORD`: SMTP login password (optional)
- `SMTP_FROM`: Sender address (default `alpha-signals@noreply.local`)
