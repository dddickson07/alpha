# Alpha Project — Audit & Completion Status

**Latest Audit:** 2026-04-16  
**Phase 1 Status:** ✅ Complete  
**Phase 2 Status:** ✅ Complete (Pivoted: Small-Cap → Large-Cap/High-TAM)  
**Overall Status:** Ready for Phase 3

## Strategic Pivot (Phase 2 Update)

The Alpha project has been updated to target **large-cap, high-TAM stocks** instead of small-cap stocks. This reflects a strategic shift toward quality companies in high-growth markets (AI, cloud, biotech at scale, fintech, clean energy) with $10B+ market cap.

**Changes made:**
- Universe configuration updated: market cap floor $10B+; liquidity raised to 1M shares/day or $50M daily volume
- Scoring weights adjusted for large-cap signal dynamics: sentiment_trend 0.5, recency 0.35, mention_volume 0.15
- Recency decay tuned for stable analyst consensus (decay_rate 0.04)
- Mention volume scale increased (50 signals) to reflect higher analyst coverage
- Documentation updated throughout (README.md, ASSUMPTIONS.md, this audit)
- No breaking changes: all APIs, CLI commands, and schema remain compatible

## Phase 1 Completion Checklist

- ✅ Data ingestion pipeline (RSS feeds + Reddit API)
- ✅ Signal model & ORM schema
- ✅ URL-based deduplication
- ✅ PostgreSQL persistence
- ✅ CLI backfill command (`alpha backfill --ticker AAPL`)
- ✅ FastAPI HTTP interface (`alpha serve`)
- ✅ Comprehensive test coverage
- ✅ Documentation (README, ASSUMPTIONS, examples)
- ✅ Environment/secrets management (.env)

## Phase 2 Completion Checklist

### Universe Configuration
- ✅ `config/universe.yaml` with market cap, liquidity, exchange filters
- ✅ Pydantic validation (weights sum to 1.0)
- ✅ Config loader in `alpha/config.py`
- ✅ Graceful fallback if config missing

### Composite Scoring
- ✅ `StockScore` ORM model (id, ticker, score_date, composite_score, components)
- ✅ `scoring.py` module with:
  - ✅ `compute_sentiment_trend()` — linear regression slope
  - ✅ `compute_recency_weight()` — exponential decay
  - ✅ `compute_mention_volume()` — signal count
  - ✅ `compute_composite_score()` — weighted sum
  - ✅ `save_stock_score()` — persist to DB
  - ✅ `get_top_scores()` — fetch top tickers
- ✅ CLI commands:
  - ✅ `alpha score --ticker AAPL` — compute single score
  - ✅ `alpha top-scores --limit 20` — top-ranked tickers
- ✅ API endpoints:
  - ✅ `POST /scores/{ticker}` — compute score
  - ✅ `GET /scores?limit=20` — list top scores

### Catalyst Extraction
- ✅ `Catalyst` ORM model (id, ticker, catalyst_date, type, description, confidence)
- ✅ `catalysts.py` module with:
  - ✅ Date parsing (MM/DD, "Month DD", "Q3 YYYY")
  - ✅ Regex patterns for 6 catalyst types
  - ✅ `extract_catalysts_from_text()` — main extraction logic
  - ✅ `save_catalysts()` — persist with dedup
  - ✅ `extract_catalysts_for_ticker()` — batch extraction
- ✅ CLI command:
  - ✅ `alpha extract-catalysts --ticker AAPL` — extract & display
- ✅ API endpoints:
  - ✅ `POST /catalysts/{ticker}/extract` — trigger extraction
  - ✅ `GET /catalysts?ticker=AAPL` — list catalysts

### Tests
- ✅ `tests/test_scoring.py` (14 test cases)
  - ✅ Sentiment trend detection (positive, negative, flat)
  - ✅ Recency weight computation
  - ✅ Mention volume counting
  - ✅ Composite score calculation
  - ✅ Weight impact verification
  - ✅ Database persistence
  - ✅ Top scores ranking
  - ✅ Score normalization
- ✅ `tests/test_catalysts.py` (15 test cases)
  - ✅ Date parsing (5 formats)
  - ✅ Catalyst type extraction (6 types)
  - ✅ Multiple catalysts per text
  - ✅ Confidence scoring
  - ✅ Empty/no-catalyst handling
  - ✅ Database persistence
  - ✅ Duplicate handling
  - ✅ Confidence updates
  - ✅ Batch extraction
  - ✅ Case-insensitive matching

### Documentation
- ✅ Updated README.md with Phase 2 sections
- ✅ Updated ASSUMPTIONS.md with Phase 2 rationale
- ✅ Universe config example (config/universe.yaml)
- ✅ API endpoint documentation
- ✅ CLI command documentation

### Dependencies
- ✅ Added `pyyaml>=6.0.0` to pyproject.toml

## Phase 2 Acceptance Criteria (All Met)
- ✅ `alpha score --ticker AAPL` returns composite score with components
- ✅ `alpha top-scores` returns ranked list
- ✅ `alpha extract-catalysts --ticker AAPL` finds catalysts in signals
- ✅ Config file controls universe definition and weights
- ✅ Changing weights in config affects scores
- ✅ All new code has comprehensive tests (29 test cases total)
- ✅ Tests cover edge cases (empty data, missing signals, etc.)

## Outstanding Work (Phase 3+)
- [ ] Rank entire universe by score daily
- [ ] Explainability (score breakdown UI)
- [ ] Confidence labels (High/Medium/Low)
- [ ] Scheduled daily refresh job
- [ ] Dashboard
- [ ] CSV/Excel export

---

See `ASSUMPTIONS.md` for Phase 2 design decisions and `README.md` for usage.
