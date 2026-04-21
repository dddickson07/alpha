"""Tests for CSV export functionality."""

import io
import csv
from datetime import datetime, timezone

import pytest

from alpha.export import export_signals_csv, export_scores_csv
from alpha.models import Signal, StockScore


def test_export_signals_csv(test_session):
    """Test exporting signals to CSV."""
    signal1 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Test Signal 1",
        text_snippet="This is a test snippet",
        url="https://example.com/1",
        sentiment_score=0.5,
        published_at=datetime.now(timezone.utc),
    )
    signal2 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Test Signal 2",
        text_snippet="Another test snippet",
        url="https://example.com/2",
        sentiment_score=-0.3,
        published_at=datetime.now(timezone.utc),
    )

    test_session.add_all([signal1, signal2])
    test_session.commit()

    output = io.BytesIO()
    count = export_signals_csv(test_session, output, ticker="AAPL", days=30)

    assert count == 2

    output.seek(0)
    text_wrapper = io.TextIOWrapper(output, encoding="utf-8")
    reader = csv.DictReader(text_wrapper)
    rows = list(reader)

    assert len(rows) == 2
    assert rows[0]["ticker"] == "AAPL"
    assert rows[0]["source"] == "rss:test"
    # Rows are ordered by published_at desc; both have near-identical timestamps so order may vary
    tickers = {r["ticker"] for r in rows}
    assert tickers == {"AAPL"}


def test_export_signals_csv_has_correct_headers(test_session):
    """Test that exported CSV has correct headers."""
    output = io.BytesIO()
    export_signals_csv(test_session, output, days=30)

    output.seek(0)
    text = output.read().decode("utf-8")
    header_line = text.splitlines()[0]
    assert "id" in header_line
    assert "ticker" in header_line
    assert "source" in header_line
    assert "title" in header_line
    assert "sentiment_score" in header_line
    assert "published_at" in header_line


def test_export_signals_csv_with_filter(test_session):
    """Test exporting signals with ticker filter."""
    signal1 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple Signal",
        text_snippet="Test",
        url="https://example.com/1",
        sentiment_score=0.5,
        published_at=datetime.now(timezone.utc),
    )
    signal2 = Signal(
        ticker="TSLA",
        source="rss:test",
        title="Tesla Signal",
        text_snippet="Test",
        url="https://example.com/2",
        sentiment_score=0.3,
        published_at=datetime.now(timezone.utc),
    )

    test_session.add_all([signal1, signal2])
    test_session.commit()

    output = io.BytesIO()
    count = export_signals_csv(test_session, output, ticker="AAPL", days=30)

    assert count == 1

    output.seek(0)
    text_wrapper = io.TextIOWrapper(output, encoding="utf-8")
    reader = csv.DictReader(text_wrapper)
    rows = list(reader)

    assert len(rows) == 1
    assert rows[0]["ticker"] == "AAPL"


def test_export_scores_csv(test_session):
    """Test exporting scores to CSV."""
    score1 = StockScore(
        ticker="AAPL",
        score_date=datetime.now(timezone.utc),
        composite_score=0.75,
        sentiment_trend=0.6,
        recency_weight=0.8,
        mention_volume=0.7,
        signal_count=10,
    )
    score2 = StockScore(
        ticker="TSLA",
        score_date=datetime.now(timezone.utc),
        composite_score=0.65,
        sentiment_trend=0.5,
        recency_weight=0.7,
        mention_volume=0.6,
        signal_count=8,
    )

    test_session.add_all([score1, score2])
    test_session.commit()

    output = io.BytesIO()
    count = export_scores_csv(test_session, output, limit=100)

    assert count == 2

    output.seek(0)
    text_wrapper = io.TextIOWrapper(output, encoding="utf-8")
    reader = csv.DictReader(text_wrapper)
    rows = list(reader)

    assert len(rows) == 2
    # AAPL has higher score so should be first
    assert rows[0]["ticker"] == "AAPL"
    assert float(rows[0]["composite_score"]) == 0.75


def test_export_scores_csv_has_correct_headers(test_session):
    """Test that scores CSV has correct column headers."""
    output = io.BytesIO()
    export_scores_csv(test_session, output, limit=100)

    output.seek(0)
    text = output.read().decode("utf-8")
    header_line = text.splitlines()[0]
    assert "id" in header_line
    assert "ticker" in header_line
    assert "composite_score" in header_line
    assert "sentiment_trend" in header_line
    assert "signal_count" in header_line
    assert "score_date" in header_line


def test_export_scores_csv_limit(test_session):
    """Test exporting scores with limit."""
    for i in range(10):
        score = StockScore(
            ticker=f"TK{i:02d}",
            score_date=datetime.now(timezone.utc),
            composite_score=float(i) / 10,
            signal_count=i,
        )
        test_session.add(score)

    test_session.commit()

    output = io.BytesIO()
    count = export_scores_csv(test_session, output, limit=5)

    assert count == 5


def test_export_signals_csv_empty(test_session):
    """Test exporting signals when there are none returns only header."""
    output = io.BytesIO()
    count = export_signals_csv(test_session, output, ticker="ZZZZ", days=30)
    assert count == 0

    output.seek(0)
    text = output.read().decode("utf-8")
    lines = [l for l in text.splitlines() if l.strip()]
    # Only header line
    assert len(lines) == 1
    assert "ticker" in lines[0]


def test_export_signals_csv_proper_escaping(test_session):
    """Test that CSV properly escapes special characters like commas and quotes."""
    signal = Signal(
        ticker="AAPL",
        source="rss:test",
        title='Title with "quotes" and, commas',
        text_snippet="Normal snippet",
        url="https://example.com/1",
        sentiment_score=0.5,
        published_at=datetime.now(timezone.utc),
    )
    test_session.add(signal)
    test_session.commit()

    output = io.BytesIO()
    count = export_signals_csv(test_session, output, ticker="AAPL", days=30)
    assert count == 1

    output.seek(0)
    text_wrapper = io.TextIOWrapper(output, encoding="utf-8")
    reader = csv.DictReader(text_wrapper)
    rows = list(reader)

    assert len(rows) == 1
    assert 'quotes' in rows[0]["title"]
    assert 'commas' in rows[0]["title"]
