"""Integration tests for Phase 4 features."""

import io
import csv
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, MagicMock

import pytest

from alpha.export import export_signals_csv, export_scores_csv
from alpha.alerts import check_and_create_alerts, get_unseen_alerts, mark_alert_seen
from alpha.scheduler import get_watchlist_tickers, daily_refresh_job
from alpha.models import Signal, StockScore, Alert, JobLog


def test_phase4_watchlist_to_alert_flow(test_session):
    """Integration test: watchlist → score → alert."""
    ticker = "TEST"

    # 1. Add ticker to watchlist (by creating a previous score)
    old_score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc) - timedelta(days=2),
        composite_score=0.5,
        signal_count=10,
    )
    test_session.add(old_score)
    test_session.commit()

    # 2. Verify ticker in watchlist
    tickers = get_watchlist_tickers(test_session)
    assert ticker in tickers

    # 3. Create a significant score change (+0.3 > threshold 0.2)
    new_score = 0.8
    alert = check_and_create_alerts(test_session, ticker, new_score, threshold=0.2)

    # 4. Verify alert created
    assert alert is not None
    assert alert.ticker == ticker
    assert alert.seen == 0

    # 5. Mark alert as seen
    result = mark_alert_seen(test_session, alert.id)
    assert result is True

    # 6. Verify unseen alerts don't include it
    unseen = get_unseen_alerts(test_session)
    unseen_tickers = {a.ticker for a in unseen}
    assert ticker not in unseen_tickers


def test_phase4_export_workflow(test_session):
    """Integration test: create signals/scores → export to CSV."""
    ticker = "EXPORT"

    # 1. Create test data
    signal = Signal(
        ticker=ticker,
        source="rss:test",
        title="Test Signal for Export",
        text_snippet="This is export test data",
        url="https://example.com/export",
        sentiment_score=0.7,
        published_at=datetime.now(timezone.utc),
    )
    score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc),
        composite_score=0.75,
        sentiment_trend=0.6,
        recency_weight=0.8,
        mention_volume=0.7,
        signal_count=5,
    )
    test_session.add_all([signal, score])
    test_session.commit()

    # 2. Export signals
    output_signals = io.BytesIO()
    count_signals = export_signals_csv(test_session, output_signals, ticker=ticker)
    assert count_signals == 1

    # 3. Verify CSV format
    output_signals.seek(0)
    text_wrapper = io.TextIOWrapper(output_signals, encoding="utf-8")
    reader = csv.DictReader(text_wrapper)
    rows = list(reader)
    assert len(rows) == 1
    assert rows[0]["ticker"] == ticker
    assert rows[0]["sentiment_score"] == "0.7"

    # 4. Export scores
    output_scores = io.BytesIO()
    count_scores = export_scores_csv(test_session, output_scores, limit=100)
    assert count_scores >= 1

    # 5. Verify scores CSV
    output_scores.seek(0)
    text_wrapper = io.TextIOWrapper(output_scores, encoding="utf-8")
    reader = csv.DictReader(text_wrapper)
    rows = list(reader)
    assert any(r["ticker"] == ticker for r in rows)


def test_phase4_scheduler_job_logging(test_session):
    """Integration test: scheduler runs job and logs it."""
    for i in range(3):
        score = StockScore(
            ticker=f"JOB{i}",
            score_date=datetime.now(timezone.utc),
            composite_score=0.5 + i * 0.1,
        )
        test_session.add(score)
    test_session.commit()

    with patch("alpha.scheduler.get_session") as mock_get_session, \
         patch("alpha.scheduler.ingest_ticker_sync") as mock_ingest, \
         patch("alpha.scheduler.compute_composite_score") as mock_score, \
         patch("alpha.scheduler.save_stock_score") as mock_save, \
         patch("alpha.scheduler.check_and_create_alerts") as mock_alert:

        mock_get_session.return_value = test_session

        mock_ingest.return_value = {
            "ticker": "JOB0",
            "signals_fetched": 2,
            "signals_stored": 2,
            "signals_deduped": 0,
            "sources": ["rss"],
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

    logs = test_session.query(JobLog).filter(JobLog.job_type == "daily_refresh").all()
    assert len(logs) >= 1

    latest = logs[-1]
    assert latest.status == "success"
    assert latest.started_at is not None
    assert latest.finished_at is not None
    assert latest.finished_at > latest.started_at
    assert latest.tickers_processed == 3


def test_phase4_unseen_alert_badge(test_session):
    """Test unseen alert tracking for dashboard badge."""
    alerts_data = [
        {"ticker": "A1", "seen": 0},
        {"ticker": "A2", "seen": 0},
        {"ticker": "A3", "seen": 1},
        {"ticker": "A4", "seen": 0},
    ]

    for data in alerts_data:
        alert = Alert(
            ticker=data["ticker"],
            message=f"Alert for {data['ticker']}",
            score_change=0.2,
            seen=data["seen"],
        )
        test_session.add(alert)
    test_session.commit()

    unseen = get_unseen_alerts(test_session)
    assert len(unseen) == 3

    unseen_tickers = {a.ticker for a in unseen}
    assert unseen_tickers == {"A1", "A2", "A4"}


def test_phase4_csv_export_via_api_response(test_session):
    """Integration test: ensure CSV API exports return proper content-type bytes."""
    signal = Signal(
        ticker="API",
        source="rss:test",
        title="API Export Test",
        text_snippet="Test",
        url="https://example.com/api",
        sentiment_score=0.3,
        published_at=datetime.now(timezone.utc),
    )
    test_session.add(signal)
    test_session.commit()

    output = io.BytesIO()
    count = export_signals_csv(test_session, output, ticker="API", days=30)
    assert count == 1

    # Validate it's valid UTF-8 bytes (suitable for StreamingResponse)
    output.seek(0)
    raw_bytes = output.read()
    decoded = raw_bytes.decode("utf-8")
    assert "API" in decoded
    assert "ticker" in decoded  # Header present


def test_phase4_alert_threshold_configurable(test_session):
    """Test that alert threshold is respected at different values."""
    ticker = "THRESH"

    old_score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc) - timedelta(days=2),
        composite_score=0.5,
        signal_count=5,
    )
    test_session.add(old_score)
    test_session.commit()

    # Change of 0.15 — no alert at default threshold (0.2)
    no_alert = check_and_create_alerts(test_session, ticker, new_score=0.65, threshold=0.2)
    assert no_alert is None

    # Same change with lower threshold (0.1) — alert fires
    alert = check_and_create_alerts(test_session, ticker, new_score=0.65, threshold=0.1)
    assert alert is not None
