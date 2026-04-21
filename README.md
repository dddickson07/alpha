# Alpha: Large-Cap & High-TAM Stock Signal Aggregator

**⚠️ DISCLAIMER:** Alpha is a research aid only. It does not provide financial advice, execute trades, or guarantee accuracy. Always conduct your own due diligence before making investment decisions.

## Overview

Alpha ingests public signals (news, SEC filings, social media) about large-cap and high-TAM stocks, deduplicates them, and surfaces them via a simple API and CLI. Focused on quality companies in high-growth markets (AI, cloud, biotech at scale, etc.) with $10B+ market cap. Phase 1 focuses on building a robust data spine: reliable ingestion, normalization, and deduplication.

### Current Status: Phase 4 MVP
- ✅ Multi-source ingestion (RSS feeds, Reddit)
- ✅ Signal normalization to common model
- ✅ URL + fuzzy text deduplication
- ✅ PostgreSQL persistence
- ✅ FastAPI HTTP interface
- ✅ CLI backfill tool
- ✅ (Phase 2) Stock universe config, composite scoring, catalyst extraction
- ✅ (Phase 4) Dashboard (Streamlit), CSV export, scheduled daily refresh, in-app alerts
- ⏳ (Phase 3) Ranked recommendations with explainability

---

## Quick Start

### Prerequisites
- Python 3.10+
- PostgreSQL 12+
- (Optional) Redis for caching

### Installation

1. Clone and install:
```bash
cd /path/to/Alpha
pip install -e .
```

2. Set up environment:
```bash
cp .env.example .env
# Edit .env with your PostgreSQL URL and (optionally) Reddit API credentials
```

3. Initialize database:
```bash
alpha init
```

### Your First Backfill

```bash
# Backfill last 30 days of signals for Apple
alpha backfill --ticker AAPL --days 30

# Check the results
alpha list-signals --ticker AAPL --limit 10
```

### Start the API Server

```bash
alpha serve
# Visit http://localhost:8000/docs for interactive API explorer
```

---

## Architecture

### Data Flow

```
RSS Feeds / Reddit
        |
        v
    Ingest Pipeline
   (fetch raw signals)
        |
        v
   Deduplication
(URL + fuzzy text)
        |
        v
  Signal Normalization
(ticker, source, sentiment)
        |
        v
   PostgreSQL
   (persistence)
        |
        v
   FastAPI / CLI
   (query & export)
```

### Signal Model

Each ingested signal normalizes to:

```python
Signal(
    id: int,                    # Primary key
    ticker: str,                # "AAPL", "TSLA", etc.
    source: str,                # "rss:sec_filings", "reddit:wallstreetbets"
    title: str,                 # Headline/title
    text_snippet: str,          # First 500 chars of body
    url: str,                   # Canonical source URL
    sentiment_score: float,     # -1 (bearish) to +1 (bullish), rule-based
    published_at: datetime,     # When source published
    created_at: datetime,       # When ingested into Alpha
    dedup_hash: str,            # SHA256 of normalized text
)
```

### Sources

#### RSS (Always Available)
- SEC EDGAR filings (8-K, 10-Q, 10-K, etc.)
- Financial news aggregators (as configured)
- **Rate limit:** 1 request per feed, no backoff needed
- **Coverage:** ~5,000 public companies

#### Reddit (Optional, if API credentials provided)
- Subreddits: r/investing, r/stocks, r/wallstreetbets
- Posts and comments mentioning ticker
- **Rate limit:** 60 requests/minute (PRAW handles backoff)
- **Note:** Requires Reddit API credentials in `.env`

---

## CLI Reference

### Initialization
```bash
alpha init          # Create database schema
alpha reset --force # Drop all tables (dev only)
```

### Data Ingestion
```bash
# Backfill last 30 days for ticker
alpha backfill --ticker AAPL --days 30

# Backfill last 7 days using only RSS
alpha backfill --ticker TSLA --days 7 --sources rss

# Backfill using multiple sources
alpha backfill --ticker NVDA --days 60 --sources rss --sources reddit
```

### Query Signals
```bash
# List all signals
alpha list-signals

# Filter by ticker
alpha list-signals --ticker AAPL --limit 50

# Filter by source
alpha list-signals --source "rss:sec_filings"

# Export as JSON
alpha list-signals --ticker AAPL --json > signals.json
```

### Statistics
```bash
alpha stats   # Show total signals, unique tickers, sources, etc.
```

### API Server
```bash
alpha serve            # Start on localhost:8000
alpha serve --reload   # Enable auto-reload (development)
alpha serve --host 0.0.0.0 --port 8001
```

---

## HTTP API Reference

### Health Check
```
GET /health
```

### List Signals
```
GET /signals?ticker=AAPL&source=rss:sec_filings&limit=100&offset=0
```
Returns paginated list of signals with optional filtering.

### Get Signal Details
```
GET /signals/{signal_id}
```

### Backfill (Async)
```
POST /backfill
Content-Type: application/json

{
  "ticker": "AAPL",
  "days": 30,
  "sources": ["rss", "reddit"]
}
```
Triggers a backfill job and returns summary stats.

### Statistics
```
GET /stats
```
Returns total signals, unique tickers, source breakdown.

### Interactive Docs
```
GET /docs          # Swagger UI
GET /redoc         # ReDoc
```

---

## Configuration

### Environment Variables

Create `.env` with:

```bash
# Required
DATABASE_URL=postgresql://user:password@localhost/alpha_db

# Optional
REDIS_URL=redis://localhost:6379
REDDIT_CLIENT_ID=your_client_id
REDDIT_CLIENT_SECRET=your_client_secret
API_HOST=127.0.0.1
API_PORT=8000
LOG_LEVEL=INFO
```

### Default Config Values (alpha/config.py)

- `BACKFILL_DEFAULT_DAYS`: 30
- `FUZZY_MATCH_THRESHOLD`: 0.95 (95% text similarity = duplicate)
- `DEDUP_LOOKBACK_DAYS`: 90 (only check signals < 90 days old)
- `RSS_TIMEOUT`: 10 seconds
- `REDDIT_TIMEOUT`: 10 seconds

---

## Adding a New Data Source

Adding a new source takes < 30 minutes. Here's the pattern:

### Step 1: Create Source Adapter

Create a new class in `alpha/sources.py`:

```python
class YourSource(BaseSource):
    """Ingest signals from Your Data Source."""

    async def fetch_signals(self, ticker: str, days: int = 30) -> list[dict]:
        """Fetch signals for a ticker."""
        signals = []
        # 1. Fetch raw data from API/feed
        # 2. Filter for ticker mentions
        # 3. Normalize to dict with keys:
        #    - source: str (e.g., "your_source:subtype")
        #    - title: str
        #    - text_snippet: str
        #    - url: str
        #    - published_at: datetime
        #    - sentiment_score: float (-1 to +1)
        signals.append({...})
        return signals
```

### Step 2: Register in Ingest Pipeline

Edit `alpha/ingest.py`:

```python
from alpha.sources import YourSource

class SignalIngestionPipeline:
    def __init__(self, session: Session):
        self.your_source = YourSource()

    async def ingest_ticker(self, ticker, days=30, sources=None):
        if "your_source" in sources:
            your_signals = await self.your_source.fetch_signals(ticker, days)
            all_raw_signals.extend([...])
```

### Step 3: Update CLI/API

In `alpha/cli.py` and `alpha/api.py`, update default sources:

```python
sources = request.sources or ["rss", "reddit", "your_source"]
```

### Step 4: Test

```bash
alpha backfill --ticker AAPL --days 7 --sources your_source
alpha list-signals --source your_source:subtype
```

### Example: Simple Hacker News Source

```python
class HackerNewsSource(BaseSource):
    async def fetch_signals(self, ticker: str, days: int = 30) -> list[dict]:
        signals = []
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        
        async with aiohttp.ClientSession() as session:
            async with session.get("https://hacker-news.firebaseio.com/v0/topstories.json") as resp:
                story_ids = await resp.json()
                
                for story_id in story_ids[:100]:  # Top 100 stories
                    story_url = f"https://hacker-news.firebaseio.com/v0/item/{story_id}.json"
                    async with session.get(story_url) as story_resp:
                        story = await story_resp.json()
                        
                        # Check if ticker mentioned in title
                        if ticker.upper() not in story.get("title", "").upper():
                            continue
                        
                        signals.append({
                            "source": "hackernews",
                            "title": story["title"],
                            "text_snippet": story.get("text", "")[:500],
                            "url": story.get("url", ""),
                            "published_at": datetime.fromtimestamp(story["time"], tz=timezone.utc),
                            "sentiment_score": compute_sentiment(story["title"]),
                        })
        
        return signals
```

---

## Database Schema

```sql
-- Signals table
CREATE TABLE signals (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    source VARCHAR(100) NOT NULL,
    title VARCHAR(500) NOT NULL,
    text_snippet TEXT,
    url VARCHAR(2048) NOT NULL,
    sentiment_score FLOAT,
    published_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT NOW(),
    dedup_hash VARCHAR(64),
    INDEX (ticker),
    INDEX (source),
    INDEX (url, ticker),
    INDEX (dedup_hash),
    INDEX (published_at)
);

-- Dedup audit log
CREATE TABLE dedup_logs (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    source VARCHAR(100) NOT NULL,
    url VARCHAR(2048) NOT NULL,
    dedup_method VARCHAR(50) NOT NULL,  -- "exact_url" or "fuzzy_text"
    duplicate_of_id INT,  -- Reference to signals.id
    created_at TIMESTAMP DEFAULT NOW()
);
```

---

## Testing

### Running Tests

```bash
pytest tests/ -v
```

### Example Test Structure

```python
# tests/test_dedup.py
from alpha.dedup import deduplicate_signal
from alpha.models import Signal, get_session

def test_duplicate_url_detection():
    session = get_session()
    # Add a signal
    signal = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Test",
        url="https://example.com/news/1",
        published_at=datetime.now(timezone.utc),
    )
    session.add(signal)
    session.commit()
    
    # Check dedup
    is_dup, dup_id = deduplicate_signal(
        session, "AAPL", "https://example.com/news/1", "Test news"
    )
    assert is_dup
    assert dup_id == signal.id
```

---

## Troubleshooting

### "connect() missing 1 required positional argument: 'dsn'"
Your `DATABASE_URL` environment variable is not set. Check `.env`:
```bash
echo $DATABASE_URL
```

### "No such module 'alpha'"
Install the package in development mode:
```bash
pip install -e .
```

### RSS feeds returning 0 signals
- Check network connectivity
- Verify feed URLs are accessible
- Increase `RSS_TIMEOUT` in `.env` if feeds are slow
- Check logs: `LOG_LEVEL=DEBUG alpha backfill --ticker AAPL`

### Reddit returns no signals
- Verify `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` are set
- Check Reddit API credentials at https://www.reddit.com/prefs/apps
- Reddit API may require rate limiting; PRAW handles backoff automatically

### Duplicate signals still appearing
- Check `FUZZY_MATCH_THRESHOLD` (default 0.95 = 95% similarity)
- Lower threshold to be more aggressive:
  ```bash
  export FUZZY_MATCH_THRESHOLD=0.90
  ```
- Review dedup logs: `SELECT * FROM dedup_logs WHERE ticker='AAPL' ORDER BY created_at DESC;`

---

## Performance Notes

### Backfill Speed
- **RSS only:** ~5–10 seconds per ticker (100+ signals fetched)
- **RSS + Reddit:** ~15–30 seconds per ticker (Reddit API has rate limits)

### Deduplication
- **URL exact match:** O(1) database lookup
- **Fuzzy text hash:** Compares against recent signals (< 90 days), O(n) in-memory comparison

### Scaling Considerations (Phase 2+)
- **Redis dedup cache:** Speed up fuzzy matching for high-volume backfills
- **Bulk indexing:** Use Postgres COPY for large imports
- **Scheduled jobs:** Celery or APScheduler for distributed daily refreshes
- **Caching layer:** Redis for frequently accessed signal lists

---

## Phase 2: Stock Universe & Scoring

Alpha Phase 2 adds universe filtering, composite signal scoring, and catalyst extraction. The universe is now focused on **large-cap, high-TAM stocks** ($10B+ market cap) in growth sectors like AI, cloud, biotech (large-cap), fintech, and clean energy.

### Universe Configuration

Define your large-cap universe in `config/universe.yaml`:

```yaml
market_cap:
  min_usd_millions: 10000      # $10B+ large-cap floor
  max_usd_millions: null       # No upper limit

liquidity:
  min_daily_volume_shares: 1000000        # 1M+ shares/day
  min_daily_dollar_volume: 50000000       # $50M+ daily volume

exchanges:
  - NYSE
  - NASDAQ

focus_sectors:
  - "AI & Machine Learning"
  - "Cloud Infrastructure"
  - "Semiconductors"
  - "Biotechnology (Large-cap)"
  - "Clean Energy"

tam_bias: true                  # Prefer $50B+ TAM companies

scoring:
  sentiment_trend_weight: 0.5   # Sentiment direction (key for large-caps)
  recency_weight: 0.35          # Age-weighted importance
  mention_volume_weight: 0.15   # Less important (always highly covered)
```

Weights are tunable and must sum to 1.0. Load config at startup:

```python
from alpha.config import universe_config
print(universe_config.market_cap.min_usd_millions)  # 10000
```

### Composite Scoring

Compute daily scores for tickers using three components:

1. **Sentiment Trend** (0.4 weight): Slope of sentiment over recent signals
   - Positive trend = bullish
   - Negative trend = bearish

2. **Recency Weight** (0.3 weight): Exponential decay of signal age
   - Recent signals (days old) have high weight
   - Old signals decay exponentially

3. **Mention Volume** (0.3 weight): Signal count in rolling window
   - More mentions = stronger signal

#### CLI: Compute Score

```bash
# Score a single ticker
alpha score --ticker AAPL

# Output as JSON
alpha score --ticker AAPL --json

# Show top 20 scores
alpha top-scores --limit 20
```

#### API: Score Endpoints

```
POST /scores/{ticker}
  → Computes and saves score for ticker

GET /scores?limit=20
  → Lists top-ranked tickers by recent score
```

### Catalyst Extraction

Extract key events (earnings, FDA decisions, mergers, etc.) from signals using regex patterns.

#### Supported Catalyst Types

- `earnings`: Q1/Q2/Q3/Q4 earnings, quarterly results
- `fda_decision`: FDA approval, clinical trial decisions
- `merger`: Merger closes, acquisition closes
- `product_launch`: New product/service launches
- `dividend`: Dividend announcements
- `earnings_call`: Conference calls

#### CLI: Extract Catalysts

```bash
# Extract catalysts for a ticker
alpha extract-catalysts --ticker AAPL

# Output as JSON
alpha extract-catalysts --ticker AAPL --json
```

#### API: Catalyst Endpoints

```
POST /catalysts/{ticker}/extract
  → Extracts and saves catalysts from recent signals for ticker

GET /catalysts?ticker=AAPL&limit=100
  → Lists catalysts, optionally filtered by ticker
```

### Database Schema Additions (Phase 2)

#### stock_scores table
```sql
CREATE TABLE stock_scores (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    score_date TIMESTAMP NOT NULL,
    composite_score FLOAT NOT NULL,
    sentiment_trend FLOAT,
    recency_weight FLOAT,
    mention_volume FLOAT,
    signal_count INT,
    computed_at TIMESTAMP DEFAULT NOW(),
    INDEX (ticker, score_date)
);
```

#### catalysts table
```sql
CREATE TABLE catalysts (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(10) NOT NULL,
    catalyst_date TIMESTAMP,
    catalyst_type VARCHAR(100) NOT NULL,
    description TEXT NOT NULL,
    source_signal_id INT,  -- FK to signals.id
    confidence FLOAT DEFAULT 0.5,
    extracted_at TIMESTAMP DEFAULT NOW(),
    INDEX (ticker, catalyst_date)
);
```

---

## Roadmap

### Phase 1: Data Spine (✅ Complete)
✅ Multi-source ingestion, normalization, deduplication, persistence

### Phase 2: Stock Universe & Scoring (✅ Complete)
✅ Universe config (market cap, liquidity, exchanges)
✅ Composite scoring (sentiment trend, recency, volume)
✅ Catalyst extraction (earnings, FDA, mergers, etc.)
✅ CLI commands: `score`, `top-scores`, `extract-catalysts`
✅ API endpoints: `/scores/{ticker}`, `/scores`, `/catalysts`

### Phase 4: Product (✅ Complete)
✅ Dashboard (Streamlit MVP): watchlist, ticker detail, top movers, alerts
✅ CSV export (CLI + API): signals and scores
✅ Scheduled daily refresh job (APScheduler): backfill, rescore, alert
✅ In-app alerts: unseen badge, mark as seen
✅ Job logging: track scheduler runs

### Phase 3: Rankings & Explainability
- [ ] Rank stocks by composite score across universe
- [ ] Explain score components ("72% bullish, 5+ sources")
- [ ] Confidence/risk labels (High/Medium/Low)
- [ ] Sentiment swing detection

### Phase 5+: Enhancements
- [ ] Email/Slack alerts for score changes
- [ ] React frontend (replace Streamlit)
- [ ] Backtesting module
- [ ] Advanced filtering (sector, market cap, TAM)
- [ ] Persistent job scheduler (Celery + Redis)

---

## Contributing

This is a solo project, but you can extend it locally:

1. Add new sources in `alpha/sources.py`
2. Improve sentiment scoring in `alpha/sentiment.py`
3. Add tests in `tests/`
4. Document assumptions in `ASSUMPTIONS.md`

---

## Legal & Disclaimer

Alpha is **not** a financial advisor and does not guarantee accuracy. Always:
- ✅ Conduct your own due diligence
- ✅ Verify signals through official sources
- ✅ Consult a financial advisor before investing
- ❌ Do not rely solely on Alpha for investment decisions

---

## Support

- **Documentation:** See `README.md`, `ASSUMPTIONS.md`, `AUDIT.md`
- **Logs:** Set `LOG_LEVEL=DEBUG` for verbose output
- **Database:** Connect directly with `psql` to query `signals` and `dedup_logs` tables

---

**Alpha v0.1.0** — Research aid, not financial advice.
