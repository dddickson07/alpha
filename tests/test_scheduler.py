"""Tests for scheduler job logic."""

from datetime import datetime, timezone
from unittest.mock import patch, MagicMock

import pytest

from alpha.scheduler import daily_refresh_job, get_watchlist_tickers
from alpha.models import JobLog, StockScore, Signal


def test_get_watchlist_tickers(test_session):
    """Test getting list of tickers with scores."""
    for ticker in ["AAPL", "TSLA", "NVDA"]:
        score = StockScore(
            ticker=ticker,
            score_date=datetime.now(timezone.utc),
            composite_score=0.5,
        )
        test_session.add(score)

    test_session.commit()

    tickers = get_watchlist_tickers(test_session)

    assert len(tickers) == 3
    assert "AAPL" in tickers
    assert "TSLA" in tickers
    assert "NVDA" in tickers


def test_get_watchlist_tickers_empty(test_session):
    """Test getting watchlist when no scores exist."""
    tickers = get_watchlist_tickers(test_session)
    assert tickers == []


def test_get_watchlist_tickers_deduplicates(test_session):
    """Test that duplicate tickers are deduped in watchlist."""
    for i in range(3):
        score = StockScore(
            ticker="AAPL",
            score_date=datetime.now(timezone.utc),
            composite_score=0.5 + i * 0.1,
        )
        test_session.add(score)
    test_session.commit()

    tickers = get_watchlist_tickers(test_session)
    assert tickers.count("AAPL") == 1


def test_daily_refresh_job_success(test_session):
    """Test daily refresh job completes successfully with logging."""
    # Add a ticker to watchlist
    score = StockScore(
        ticker="TEST",
        score_date=datetime.now(timezone.utc),
        composite_score=0.5,
    )
    test_session.add(score)
    test_session.commit()

    # Patch at module level so the job uses the test session indirectly
    with patch("alpha.scheduler.get_session") as mock_get_session, \
         patch("alpha.scheduler.ingest_ticker_sync") as mock_ingest, \
         patch("alpha.scheduler.compute_composite_score") as mock_score, \
         patch("alpha.scheduler.save_stock_score") as mock_save, \
         patch("alpha.scheduler.check_and_create_alerts") as mock_alert:

        mock_get_session.return_value = test_session

        mock_ingest.return_value = {
            "ticker": "TEST",
            "signals_fetched": 5,
            "signals_stored": 5,
            "signals_deduped": 0,
            "sources": ["rss", "reddit"],
        }

        mock_score.return_value = {
            "composite_score": 0.6,
            "sentiment_trend": 0.5,
            "recency_weight": 0.7,
            "mention_volume": 0.6,
            "signal_count": 5,
        }

        mock_saved = MagicMock()
        mock_saved.composite_score = 0.6
        mock_save.return_value = mock_saved

        daily_refresh_job()

        assert mock_ingest.called
        assert mock_score.called
        assert mock_save.called

    # Check job log was created
    logs = test_session.query(JobLog).filter(JobLog.job_type == "daily_refresh").all()
    assert len(logs) >= 1
    latest_log = logs[-1]
    assert latest_log.status == "success"
    assert latest_log.tickers_processed >= 1
    assert latest_log.finished_at is not None


def test_daily_refresh_job_creates_job_log(test_session):
    """Test that daily refresh job creates JobLog entry."""
    score = StockScore(
        ticker="TEST2",
        score_date=datetime.now(timezone.utc),
        composite_score=0.5,
    )
    test_session.add(score)
    test_session.commit()

    with patch("alpha.scheduler.get_session") as mock_get_session, \
         patch("alpha.scheduler.ingest_ticker_sync") as mock_ingest, \
         patch("alpha.scheduler.compute_composite_score") as mock_score, \
         patch("alpha.scheduler.save_stock_score") as mock_save:

        mock_get_session.return_value = test_session

        mock_ingest.return_value = {
            "ticker": "TEST2",
            "signals_fetched": 0,
            "signals_stored": 0,
            "signals_deduped": 0,
            "sources": ["rss"],
        }

        mock_score.return_value = {"composite_score": 0.5, "signal_count": 0}
        mock_saved = MagicMock()
        mock_saved.composite_score = 0.5
        mock_save.return_value = mock_saved

        daily_refresh_job()

    logs = test_session.query(JobLog).filter(JobLog.job_type == "daily_refresh").all()
    assert len(logs) >= 1
    latest = logs[-1]
    assert latest.status == "success"
    assert latest.started_at is not None
    assert latest.finished_at is not None
    assert (latest.finished_at - latest.started_at).total_seconds() >= 0


def test_daily_refresh_job_log_on_empty_watchlist(test_session):
    """Test job creates a success log even when watchlist is empty."""
    with patch("alpha.scheduler.get_session") as mock_get_session:
        mock_get_session.return_value = test_session
        daily_refresh_job()

    logs = test_session.query(JobLog).filter(JobLog.job_type == "daily_refresh").all()
    assert len(logs) >= 1
    assert logs[-1].status == "success"
    assert logs[-1].tickers_processed == 0


def test_daily_refresh_job_handles_ticker_error(test_session):
    """Test that job continues processing remaining tickers if one fails."""
    for ticker in ["GOOD", "BAD", "ALSO_GOOD"]:
        score = StockScore(
            ticker=ticker,
            score_date=datetime.now(timezone.utc),
            composite_score=0.5,
        )
        test_session.add(score)
    test_session.commit()

    call_count = {"n": 0}

    def mock_ingest(session, ticker, days, sources):
        call_count["n"] += 1
        if ticker == "BAD":
            raise RuntimeError("Simulated failure for BAD ticker")
        return {"ticker": ticker, "signals_fetched": 1, "signals_stored": 1, "signals_deduped": 0, "sources": sources}

    with patch("alpha.scheduler.get_session") as mock_get_session, \
         patch("alpha.scheduler.ingest_ticker_sync", side_effect=mock_ingest), \
         patch("alpha.scheduler.compute_composite_score") as mock_score, \
         patch("alpha.scheduler.save_stock_score") as mock_save, \
         patch("alpha.scheduler.check_and_create_alerts"):

        mock_get_session.return_value = test_session
        mock_score.return_value = {"composite_score": 0.5, "signal_count": 1}
        mock_saved = MagicMock()
        mock_saved.composite_score = 0.5
        mock_save.return_value = mock_saved

        daily_refresh_job()

    # All 3 tickers attempted; job still succeeded
    assert call_count["n"] == 3
    logs = test_session.query(JobLog).filter(JobLog.job_type == "daily_refresh").all()
    assert logs[-1].status == "success"
    # Only 2 tickers processed successfully (GOOD and ALSO_GOOD)
    assert logs[-1].tickers_processed == 2
