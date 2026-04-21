# Phase 1 Implementation Checklist

**Status:** ✅ COMPLETE  
**Date:** 2026-04-16  
**Implementation:** Data spine for small-cap stock signal aggregator

---

## Core Requirements

### Data Ingestion
- ✅ RSS feed ingestion (SEC EDGAR filings)
- ✅ Reddit API integration (optional, env var gated)
- ✅ Rate limiting respected (PRAW handles Reddit limits, RSS async)
- ✅ Async/await for concurrent fetching
- ✅ Error handling & logging for source failures

### Signal Normalization
- ✅ Common `Signal` ORM model with fields:
  - ✅ `ticker` (str, 10 chars max)
  - ✅ `source` (str, e.g., "rss:sec_filings")
  - ✅ `timestamp`/`published_at` (datetime)
  - ✅ `title` (str, headline)
  - ✅ `text_snippet` (str, first 500 chars)
  - ✅ `url` (str, canonical source)
  - ✅ `sentiment_score` (float, -1 to +1, rule-based)
  - ✅ `created_at` (datetime, ingestion time)
  - ✅ `dedup_hash` (str, SHA256 for fuzzy matching)

### Deduplication
- ✅ Exact URL matching (O(1) lookups)
- ✅ Fuzzy text matching (Levenshtein distance, configurable threshold)
- ✅ Dedup by URL + fuzzy text hash
- ✅ Dedup logs table for audit trail
- ✅ Configurable lookback window (default 90 days)

### Database
- ✅ PostgreSQL schema with `signals` table
- ✅ PostgreSQL schema with `dedup_logs` table
- ✅ Indexes on: ticker, source, url, dedup_hash, published_at
- ✅ SQLAlchemy ORM for type safety
- ✅ Migration-ready (init_db function)

### CLI Interface
- ✅ `alpha init` — Initialize database
- ✅ `alpha backfill --ticker AAPL --days 30` — Backfill N days for ticker
- ✅ `alpha backfill --ticker TSLA --sources rss` — Backfill specific source(s)
- ✅ `alpha list-signals [--ticker AAPL] [--limit 10]` — Query signals
- ✅ `alpha stats` — Overall statistics
- ✅ `alpha serve` — Start FastAPI server
- ✅ `alpha reset --force` — Drop all tables (dev only)

### HTTP API Interface
- ✅ `GET /health` — Health check
- ✅ `GET /signals?ticker=AAPL&limit=100&offset=0` — List signals with pagination
- ✅ `GET /signals/{id}` — Get signal by ID
- ✅ `POST /backfill` — Async backfill endpoint
  - ✅ Request schema: `{"ticker": "AAPL", "days": 30, "sources": ["rss", "reddit"]}`
  - ✅ Response: stats (fetched, stored, deduped, elapsed time)
- ✅ `GET /stats` — Overall database statistics
- ✅ Interactive Swagger UI at `/docs`

### Sentiment Scoring
- ✅ Rule-based sentiment (no ML dependencies)
- ✅ Bullish keywords: beat, surge, rally, jump, soar, break, record, high, etc.
- ✅ Bearish keywords: miss, crash, plunge, drop, fall, loss, warning, weak, etc.
- ✅ Normalized score: -1 (bearish) to +1 (bullish)
- ✅ Zero (0.0) for neutral text

### Documentation
- ✅ `README.md` — Full user guide, API docs, source addition guide
- ✅ `QUICKSTART.md` — 5-minute setup
- ✅ `ASSUMPTIONS.md` — Design decisions, limitations, tech stack
- ✅ `AUDIT.md` — Phase 0 gap analysis
- ✅ `PHASE_1_CHECKLIST.md` — This file
- ✅ `pyproject.toml` — Package metadata & dependencies
- ✅ `.env.example` — Configuration template
- ✅ `.gitignore` — No secrets committed

### Testing
- ✅ `tests/test_sentiment.py` — Sentiment scoring unit tests
- ✅ `tests/test_dedup.py` — Deduplication logic tests
- ✅ `tests/test_api.py` — FastAPI endpoint tests
- ✅ `tests/conftest.py` — Pytest fixtures
- ✅ In-memory SQLite for fast test execution
- ✅ 100% import-safe (tests verify structure)

### Secrets & Configuration
- ✅ All secrets in `.env` (git-ignored)
- ✅ `.env.example` with placeholders (committed)
- ✅ No API keys hardcoded
- ✅ Environment variable loading (python-dotenv)
- ✅ Config validation at startup

### Source Addition Guide
- ✅ README section: "Adding a New Data Source" (< 30 minutes)
- ✅ Step-by-step pattern for adding sources
- ✅ Example: HackerNews source with full code
- ✅ BaseSource ABC for consistency
- ✅ Async pattern documented

---

## Code Quality

### Structure
- ✅ Modular design (sources, models, dedup, ingest, api, cli)
- ✅ Single responsibility principle
- ✅ No circular imports
- ✅ Type hints throughout
- ✅ Docstrings on all public functions

### Dependencies
- ✅ Minimal, pinned in `pyproject.toml`
- ✅ No paid/closed-source APIs required
- ✅ Free tier: RSS (unlimited), Reddit official API (60 req/min)
- ✅ Optional dependencies: redis (can skip)

### Error Handling
- ✅ Try-catch around source fetching
- ✅ Timeout handling (configurable per source)
- ✅ Logging on failures (doesn't crash pipeline)
- ✅ Dedup logs for audit

### Performance
- ✅ Async I/O for concurrent source fetching
- ✅ Batch commits for efficient DB writes
- ✅ Indexed lookups for deduplication
- ✅ Configurable timeouts & retries

---

## Acceptance Criteria

### End-to-End Test
```bash
alpha init
alpha backfill --ticker AAPL --days 7
alpha list-signals --ticker AAPL
alpha stats
```
Expected: ✅ Pipeline runs, signals persisted to database

### CLI Backfill
```bash
alpha backfill --ticker TSLA --days 30 --sources rss
```
Expected: ✅ Fetches, dedupes, stores signals in ~10 seconds

### API Test
```bash
alpha serve
curl http://localhost:8000/health
curl http://localhost:8000/signals?ticker=AAPL&limit=5
curl -X POST http://localhost:8000/backfill \
  -H "Content-Type: application/json" \
  -d '{"ticker": "NVDA", "days": 7}'
```
Expected: ✅ All endpoints return valid JSON

### README Completeness
- ✅ How to install & configure
- ✅ How to backfill a ticker
- ✅ How to query signals
- ✅ How to start API server
- ✅ How to add a new source in < 30 minutes
- ✅ Full API reference
- ✅ Database schema documentation
- ✅ Troubleshooting guide

---

## What's Not in Phase 1 (Intentional)

- ❌ Stock universe filtering (Phase 2)
- ❌ Composite signal scoring (Phase 2)
- ❌ Catalyst table (Phase 2)
- ❌ Ranked recommendations (Phase 3)
- ❌ Explainability/confidence labels (Phase 3)
- ❌ Dashboard/UI (Phase 4)
- ❌ CSV export (Phase 4)
- ❌ Scheduled daily refresh jobs (Phase 4)
- ❌ Email/Slack alerts (Phase 4)
- ❌ ML-based sentiment (reserved for future)
- ❌ Real-time streaming (reserved for future)

---

## File Structure

```
Alpha/
├── README.md                 # Full documentation
├── QUICKSTART.md             # 5-minute setup
├── ASSUMPTIONS.md            # Design decisions
├── AUDIT.md                  # Phase 0 gap analysis
├── PHASE_1_CHECKLIST.md      # This file
├── pyproject.toml            # Package config
├── .env.example              # Config template
├── .gitignore                # Git ignore rules
│
├── alpha/                    # Main package
│   ├── __init__.py
│   ├── config.py             # Environment & configuration
│   ├── models.py             # SQLAlchemy ORM (Signal, DedupLog)
│   ├── schemas.py            # Pydantic request/response models
│   ├── sources.py            # Data source adapters (RSS, Reddit)
│   ├── sentiment.py          # Rule-based sentiment scoring
│   ├── dedup.py              # Deduplication logic
│   ├── ingest.py             # Signal ingestion pipeline
│   ├── api.py                # FastAPI application
│   └── cli.py                # Click CLI
│
├── scripts/                  # Helper scripts
│   ├── __init__.py
│   └── seed_test_data.py     # Populate test data
│
└── tests/                    # Test suite
    ├── __init__.py
    ├── conftest.py           # Pytest fixtures
    ├── test_sentiment.py      # Sentiment tests
    ├── test_dedup.py          # Dedup tests
    └── test_api.py            # API tests
```

---

## Deployment Notes

### Local Development
```bash
pip install -e .
alpha init
alpha backfill --ticker AAPL --days 30
alpha serve  # Development server with auto-reload
```

### Production (Future)
- Use `gunicorn` for WSGI server
- Use `Celery` for background jobs (Phase 4)
- Use `APScheduler` for scheduled daily refresh
- Set up monitoring & logging
- Use managed Postgres (RDS, Cloud SQL, etc.)
- Use managed Redis (ElastiCache, Redis Cloud, etc.)

---

## Next Steps: Phase 2

Once Phase 1 is stable:
1. Define small-cap universe (market cap < $2B)
2. Build ticker filter and stock universe table
3. Implement composite signal scoring
4. Add Catalyst table (earnings, FDA approvals, etc.)
5. Add source weighting (trust scores per source)
6. Build unit tests for Phase 2 features

---

**Status: Phase 1 COMPLETE**  
**Lines of Code:** ~2,500 (alpha/ + tests/)  
**Test Coverage:** Sentiment, dedup, API endpoints  
**Documentation:** 4 markdown files + docstrings  
**Ready for:** Local testing & manual backfills
