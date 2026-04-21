"""FastAPI application for Alpha signal aggregator."""

import asyncio
import io
import logging
import time
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from alpha.config import config
from alpha.ingest import ingest_ticker_sync
from alpha.models import Signal, get_session, init_db, StockScore, Catalyst, Alert, JobLog
from alpha.schemas import BackfillRequest, BackfillResponse, SignalResponse, StockScoreResponse, CatalystResponse, AlertResponse, JobLogResponse
from alpha.scoring import compute_composite_score, save_stock_score, get_top_scores
from alpha.catalysts import extract_catalysts_for_ticker
from alpha.export import export_signals_csv, export_scores_csv
from alpha.alerts import get_unseen_alerts, mark_alert_seen
from alpha.scheduler import start_scheduler, get_job_logs

# Configure logging
logging.basicConfig(level=config.LOG_LEVEL)
logger = logging.getLogger(__name__)

# Module-level scheduler instance so shutdown can stop it
_scheduler = None

# Initialize FastAPI
app = FastAPI(
    title="Alpha Signal Aggregator",
    description="Large-cap / high-TAM stock signal aggregator (research aid, not financial advice)",
    version="0.2.0",
)


# Startup/shutdown
@app.on_event("startup")
async def startup():
    """Initialize database on startup and start background scheduler."""
    global _scheduler
    logger.info("Initializing database...")
    init_db()
    logger.info("Database ready")

    # Start APScheduler for daily refresh
    try:
        cron = config.REFRESH_CRON
        logger.info(f"Starting background scheduler with cron: {cron}")
        _scheduler = start_scheduler(cron)
        logger.info("Scheduler started")
    except Exception as e:
        logger.error(f"Failed to start scheduler: {e}", exc_info=True)
        # Non-fatal: API continues without scheduler


@app.on_event("shutdown")
async def shutdown():
    """Stop scheduler on shutdown."""
    global _scheduler
    if _scheduler is not None:
        try:
            _scheduler.shutdown(wait=False)
            logger.info("Scheduler stopped")
        except Exception as e:
            logger.warning(f"Error stopping scheduler: {e}")


# Dependency for database session
def get_db():
    """Get database session for endpoint."""
    session = get_session()
    try:
        yield session
    finally:
        session.close()


# Health check
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "version": "0.1.0"}


# Signals endpoints
@app.get("/signals", response_model=list[SignalResponse])
async def list_signals(
    ticker: Optional[str] = None,
    source: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    """
    List signals with optional filtering.

    Parameters:
    - ticker: Filter by stock ticker (e.g., "AAPL")
    - source: Filter by source (e.g., "rss:sec_filings")
    - limit: Maximum results (default 100)
    - offset: Result offset for pagination

    **Note:** This is a research aid, not financial advice.
    """
    query = db.query(Signal)

    if ticker:
        query = query.filter(Signal.ticker == ticker.upper())

    if source:
        query = query.filter(Signal.source == source)

    signals = (
        query.order_by(Signal.published_at.desc())
        .limit(limit)
        .offset(offset)
        .all()
    )

    return signals


@app.get("/signals/{signal_id}", response_model=SignalResponse)
async def get_signal(signal_id: int, db: Session = Depends(get_db)):
    """
    Retrieve a single signal by ID.

    **Note:** This is a research aid, not financial advice.
    """
    signal = db.query(Signal).filter(Signal.id == signal_id).first()
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    return signal


@app.post("/backfill", response_model=BackfillResponse)
async def backfill_signals(
    request: BackfillRequest,
    db: Session = Depends(get_db),
):
    """
    Backfill signals for a ticker.

    This endpoint triggers a synchronous backfill of signals from available sources
    (RSS, Reddit, etc.) for the specified ticker and lookback period.

    Parameters:
    - ticker: Stock ticker to backfill (e.g., "AAPL")
    - days: Number of days to look back (default 30, max 365)
    - sources: Optional list of sources to use (defaults to all: ["rss", "reddit"])

    Returns:
    - ticker: The ticker that was backfilled
    - sources_requested: List of sources used
    - signals_fetched: Total signals fetched from sources
    - signals_stored: Signals successfully deduplicated and stored
    - signals_deduped: Signals skipped as duplicates
    - elapsed_seconds: Time taken for the operation

    **Note:** This is a research aid, not financial advice.
    """
    start_time = time.time()

    try:
        sources = request.sources or ["rss", "reddit"]
        stats = ingest_ticker_sync(
            db,
            request.ticker.upper(),
            request.days,
            sources,
        )
        elapsed = time.time() - start_time

        return BackfillResponse(
            ticker=stats["ticker"],
            sources_requested=stats["sources"],
            signals_fetched=stats["signals_fetched"],
            signals_stored=stats["signals_stored"],
            signals_deduped=stats["signals_deduped"],
            elapsed_seconds=elapsed,
        )

    except Exception as e:
        logger.error(f"Backfill failed for {request.ticker}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Backfill failed: {str(e)}")


@app.get("/stats")
async def get_stats(db: Session = Depends(get_db)):
    """
    Get overall statistics about ingested signals.

    Returns:
    - total_signals: Total signals in database
    - unique_tickers: Number of unique stock tickers
    - unique_sources: Number of unique sources
    - signals_by_ticker: Count of signals per ticker

    **Note:** This is a research aid, not financial advice.
    """
    from sqlalchemy import func

    total = db.query(func.count(Signal.id)).scalar()
    unique_tickers = db.query(func.count(func.distinct(Signal.ticker))).scalar()
    unique_sources = db.query(func.count(func.distinct(Signal.source))).scalar()

    # Signals per ticker
    by_ticker = (
        db.query(Signal.ticker, func.count(Signal.id).label("count"))
        .group_by(Signal.ticker)
        .order_by(func.count(Signal.id).desc())
        .all()
    )

    return {
        "total_signals": total,
        "unique_tickers": unique_tickers,
        "unique_sources": unique_sources,
        "signals_by_ticker": {ticker: count for ticker, count in by_ticker},
    }


@app.post("/scores/{ticker}")
async def compute_score_for_ticker(ticker: str, db: Session = Depends(get_db)):
    """
    Compute and save composite score for a ticker.

    The score is a weighted combination of:
    - sentiment_trend: Slope of sentiment_score over recent signals
    - recency_weight: Exponential decay based on signal age
    - mention_volume: Count of signals in rolling window

    Weights are tunable via config/universe.yaml

    Parameters:
    - ticker: Stock ticker (e.g., "AAPL")

    **Note:** This is a research aid, not financial advice.
    """
    ticker = ticker.upper()

    try:
        # Compute score components
        score_dict = compute_composite_score(db, ticker)

        # Save to database
        saved_score = save_stock_score(db, ticker, **score_dict)

        return {
            "ticker": ticker,
            "composite_score": saved_score.composite_score,
            "sentiment_trend": saved_score.sentiment_trend,
            "recency_weight": saved_score.recency_weight,
            "mention_volume": saved_score.mention_volume,
            "signal_count": saved_score.signal_count,
            "score_date": saved_score.score_date,
        }
    except Exception as e:
        logger.error(f"Score computation failed for {ticker}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Score computation failed: {str(e)}")


@app.get("/scores", response_model=list[StockScoreResponse])
async def list_scores(limit: int = 20, offset: int = 0, db: Session = Depends(get_db)):
    """
    Get top-ranked tickers by recent composite score.

    Returns the highest-scoring stocks from the past day, useful for
    identifying potential opportunities based on recent signal sentiment,
    recency, and volume.

    Parameters:
    - limit: Maximum results (default 20)
    - offset: Result offset for pagination

    **Note:** This is a research aid, not financial advice.
    """
    try:
        from datetime import datetime, timedelta, timezone

        cutoff = datetime.now(timezone.utc) - timedelta(days=1)
        scores = (
            db.query(StockScore)
            .filter(StockScore.score_date >= cutoff)
            .order_by(StockScore.composite_score.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        return scores
    except Exception as e:
        logger.error(f"Failed to retrieve scores: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to retrieve scores: {str(e)}")


@app.get("/catalysts", response_model=list[CatalystResponse])
async def list_catalysts(ticker: Optional[str] = None, limit: int = 100, offset: int = 0, db: Session = Depends(get_db)):
    """
    List upcoming or recent catalyst events.

    Catalysts are extracted from signal text and represent key events
    like earnings, FDA decisions, mergers, product launches, etc.

    Parameters:
    - ticker: Filter by stock ticker (e.g., "AAPL")
    - limit: Maximum results (default 100)
    - offset: Result offset for pagination

    **Note:** This is a research aid, not financial advice.
    """
    try:
        query = db.query(Catalyst)

        if ticker:
            query = query.filter(Catalyst.ticker == ticker.upper())

        catalysts = (
            query.order_by(Catalyst.catalyst_date.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        return catalysts
    except Exception as e:
        logger.error(f"Failed to retrieve catalysts: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to retrieve catalysts: {str(e)}")


@app.post("/catalysts/{ticker}/extract")
async def extract_catalysts_endpoint(ticker: str, db: Session = Depends(get_db)):
    """
    Extract and save catalysts from recent signals for a ticker.

    Uses regex and simple pattern matching to find dates and catalyst
    types (earnings, FDA decisions, mergers, etc.) in signal text.

    Parameters:
    - ticker: Stock ticker (e.g., "AAPL")

    Returns:
    - ticker: The ticker processed
    - catalysts_extracted: Count of new/updated catalysts

    **Note:** This is a research aid, not financial advice.
    """
    ticker = ticker.upper()

    try:
        count = extract_catalysts_for_ticker(db, ticker)
        return {
            "ticker": ticker,
            "catalysts_extracted": count,
        }
    except Exception as e:
        logger.error(f"Catalyst extraction failed for {ticker}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Extraction failed: {str(e)}")


@app.get("/export/signals")
async def export_signals_endpoint(
    ticker: Optional[str] = None,
    days: int = 30,
    db: Session = Depends(get_db),
):
    """
    Export signals to CSV format.

    Parameters:
    - ticker: Optional ticker filter (e.g., "AAPL")
    - days: Days of lookback (default 30)

    Returns:
    CSV file with columns: id, ticker, source, title, text_snippet, url, sentiment_score, published_at, created_at

    **Note:** This is a research aid, not financial advice.
    """
    try:
        output = io.BytesIO()
        count = export_signals_csv(db, output, ticker=ticker, days=days)

        output.seek(0)
        filename = f"alpha_signals_{ticker or 'all'}_{days}d.csv" if ticker else f"alpha_signals_{days}d.csv"

        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as e:
        logger.error(f"Signal export failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")


@app.get("/export/scores")
async def export_scores_endpoint(
    limit: int = 100,
    db: Session = Depends(get_db),
):
    """
    Export composite scores to CSV format.

    Parameters:
    - limit: Maximum number of scores (default 100)

    Returns:
    CSV file with columns: id, ticker, composite_score, sentiment_trend, recency_weight, mention_volume, signal_count, score_date, computed_at

    **Note:** This is a research aid, not financial advice.
    """
    try:
        output = io.BytesIO()
        count = export_scores_csv(db, output, limit=limit)

        output.seek(0)
        filename = f"alpha_scores_top{limit}.csv"

        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    except Exception as e:
        logger.error(f"Scores export failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")


@app.get("/alerts", response_model=list[AlertResponse])
async def list_alerts(
    ticker: Optional[str] = None,
    seen: Optional[bool] = None,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    """
    List in-app alerts for score changes.

    Parameters:
    - ticker: Optional ticker filter
    - seen: Filter by seen status (True/False, None = all)
    - limit: Maximum results (default 100)
    - offset: Result offset for pagination

    Returns:
    List of alerts with ticker, message, score_change, timestamps, and seen status

    **Note:** This is a research aid, not financial advice.
    """
    try:
        query = db.query(Alert)

        if ticker:
            query = query.filter(Alert.ticker == ticker.upper())

        if seen is not None:
            query = query.filter(Alert.seen == (1 if seen else 0))

        alerts = (
            query.order_by(Alert.created_at.desc())
            .limit(limit)
            .offset(offset)
            .all()
        )
        return alerts
    except Exception as e:
        logger.error(f"Failed to retrieve alerts: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to retrieve alerts: {str(e)}")


@app.post("/alerts/{alert_id}/mark-seen")
async def mark_alert_seen_endpoint(alert_id: int, db: Session = Depends(get_db)):
    """Mark an alert as seen (legacy endpoint name)."""
    return await _do_mark_seen(alert_id, db)


@app.post("/alerts/{alert_id}/seen")
async def mark_alert_seen_v2(alert_id: int, db: Session = Depends(get_db)):
    """
    Mark an alert as seen.

    Parameters:
    - alert_id: Alert ID to mark as seen

    **Note:** This is a research aid, not financial advice.
    """
    return await _do_mark_seen(alert_id, db)


async def _do_mark_seen(alert_id: int, db: Session) -> dict:
    """Shared implementation for mark-seen endpoints."""
    try:
        alert = db.query(Alert).filter(Alert.id == alert_id).first()
        if not alert:
            raise HTTPException(status_code=404, detail="Alert not found")

        alert.seen = 1
        db.commit()
        return {"id": alert.id, "seen": True}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to mark alert seen: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to mark alert: {str(e)}")


@app.get("/job-logs", response_model=list[JobLogResponse])
async def list_job_logs(
    job_type: str = "daily_refresh",
    limit: int = 20,
    db: Session = Depends(get_db),
):
    """
    List recent scheduler job logs.

    Parameters:
    - job_type: Filter by job type (default "daily_refresh")
    - limit: Maximum results (default 20)

    Returns:
    List of job log entries with status, timestamps, tickers processed, and errors.

    **Note:** This is a research aid, not financial advice.
    """
    try:
        logs = get_job_logs(db, job_type=job_type, limit=limit)
        return logs
    except Exception as e:
        logger.error(f"Failed to retrieve job logs: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to retrieve job logs: {str(e)}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=config.API_HOST,
        port=config.API_PORT,
        reload=config.API_RELOAD,
    )
