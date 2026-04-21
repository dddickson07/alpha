"""Tests for composite scoring functionality."""

import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from alpha.models import Signal, StockScore
from alpha.scoring import (
    compute_sentiment_trend,
    compute_recency_weight,
    compute_mention_volume,
    compute_composite_score,
    save_stock_score,
    get_top_scores,
)


def create_test_signal(
    session: Session,
    ticker: str,
    sentiment_score: float = 0.5,
    days_ago: int = 0,
) -> Signal:
    """Helper to create test signals with UTC timezone."""
    signal = Signal(
        ticker=ticker,
        source="test_source",
        title="Test Signal",
        text_snippet="Test snippet",
        url=f"https://example.com/{days_ago}",
        sentiment_score=sentiment_score,
        published_at=datetime.now(timezone.utc) - timedelta(days=days_ago),
    )
    session.add(signal)
    session.commit()
    return signal


def test_sentiment_trend_positive(test_session: Session):
    """Test positive sentiment trend detection."""
    # Create signals with increasing sentiment
    for i, sentiment in enumerate([0.1, 0.3, 0.5, 0.7, 0.9]):
        create_test_signal(test_session, "AAPL", sentiment, days_ago=5-i)

    trend = compute_sentiment_trend(test_session, "AAPL", window_size=5)
    assert trend > 0, "Should detect positive trend"


def test_sentiment_trend_negative(test_session: Session):
    """Test negative sentiment trend detection."""
    # Create signals with decreasing sentiment
    for i, sentiment in enumerate([0.9, 0.7, 0.5, 0.3, 0.1]):
        create_test_signal(test_session, "AAPL", sentiment, days_ago=5-i)

    trend = compute_sentiment_trend(test_session, "AAPL", window_size=5)
    assert trend < 0, "Should detect negative trend"


def test_sentiment_trend_flat(test_session: Session):
    """Test flat sentiment trend."""
    # Create signals with constant sentiment
    for i in range(5):
        create_test_signal(test_session, "AAPL", 0.5, days_ago=5-i)

    trend = compute_sentiment_trend(test_session, "AAPL", window_size=5)
    assert abs(trend) < 0.1, "Should detect flat trend"


def test_sentiment_trend_insufficient_signals(test_session: Session):
    """Test trend with < 2 signals."""
    create_test_signal(test_session, "AAPL", 0.5)

    trend = compute_sentiment_trend(test_session, "AAPL", window_size=10)
    assert trend == 0.0, "Should return default trend for insufficient signals"


def test_recency_weight(test_session: Session):
    """Test recency weight computation."""
    # Create signals at different ages
    create_test_signal(test_session, "AAPL", 0.5, days_ago=0)  # Recent
    create_test_signal(test_session, "AAPL", 0.5, days_ago=15)
    create_test_signal(test_session, "AAPL", 0.5, days_ago=30)  # Old

    weight = compute_recency_weight(test_session, "AAPL")
    assert 0 <= weight <= 1, "Weight should be normalized"
    # Recent signals should have higher average weight
    assert weight > 0.1, "Should have meaningful weight"


def test_recency_weight_no_signals(test_session: Session):
    """Test recency weight with no signals."""
    weight = compute_recency_weight(test_session, "NONEXISTENT")
    assert weight == 0.0


def test_mention_volume(test_session: Session):
    """Test mention volume counting."""
    # Create multiple signals
    for i in range(5):
        create_test_signal(test_session, "AAPL", 0.5, days_ago=i)

    volume = compute_mention_volume(test_session, "AAPL", days=30)
    assert volume == 5, "Should count all signals in window"


def test_mention_volume_respects_window(test_session: Session):
    """Test that mention volume respects time window."""
    # Create signals outside window
    create_test_signal(test_session, "AAPL", 0.5, days_ago=31)
    create_test_signal(test_session, "AAPL", 0.5, days_ago=60)

    # Create signals inside window
    create_test_signal(test_session, "AAPL", 0.5, days_ago=10)
    create_test_signal(test_session, "AAPL", 0.5, days_ago=5)

    volume = compute_mention_volume(test_session, "AAPL", days=30)
    assert volume == 2, "Should only count signals within window"


def test_composite_score_calculation(test_session: Session):
    """Test composite score computation."""
    # Create test signals
    for i, sentiment in enumerate([0.3, 0.5, 0.7]):
        create_test_signal(test_session, "AAPL", sentiment, days_ago=i)

    score_dict = compute_composite_score(test_session, "AAPL")

    # Check all components are present
    assert "composite_score" in score_dict
    assert "sentiment_trend" in score_dict
    assert "recency_weight" in score_dict
    assert "mention_volume" in score_dict
    assert "signal_count" in score_dict

    # Composite should be in reasonable range
    assert -1 <= score_dict["composite_score"] <= 1


def test_composite_score_weights(test_session: Session):
    """Test that custom weights affect composite score."""
    # Create test signals
    for i in range(3):
        create_test_signal(test_session, "AAPL", 0.5, days_ago=i)

    # Compute with different weights
    score1 = compute_composite_score(test_session, "AAPL",
                                     sentiment_weight=0.9,
                                     recency_weight=0.05,
                                     volume_weight=0.05)

    score2 = compute_composite_score(test_session, "AAPL",
                                     sentiment_weight=0.05,
                                     recency_weight=0.05,
                                     volume_weight=0.9)

    # Scores should differ based on weights
    assert score1["composite_score"] != score2["composite_score"]


def test_save_stock_score(test_session: Session):
    """Test saving stock score to database."""
    # Create test signals
    create_test_signal(test_session, "AAPL", 0.5)

    score_dict = compute_composite_score(test_session, "AAPL")
    saved = save_stock_score(test_session, "AAPL", **score_dict)

    # Check saved object
    assert saved.ticker == "AAPL"
    assert saved.composite_score == score_dict["composite_score"]
    assert saved.signal_count == 1

    # Verify it's in database
    fetched = test_session.query(StockScore).filter(StockScore.id == saved.id).first()
    assert fetched is not None
    assert fetched.ticker == "AAPL"


def test_get_top_scores(test_session: Session):
    """Test fetching top scores."""
    # Create signals and scores for multiple tickers
    for ticker in ["AAPL", "TSLA", "NVDA"]:
        for _ in range(3):
            create_test_signal(test_session, ticker, 0.5)

    # Compute and save scores
    for ticker in ["AAPL", "TSLA", "NVDA"]:
        score_dict = compute_composite_score(test_session, ticker)
        save_stock_score(test_session, ticker, **score_dict)

    # Get top 2
    top = get_top_scores(test_session, limit=2)
    assert len(top) <= 2
    assert all(isinstance(t, tuple) and len(t) == 2 for t in top)


def test_get_top_scores_empty(test_session: Session):
    """Test getting top scores with no data."""
    top = get_top_scores(test_session, limit=10)
    assert top == []


def test_score_normalization(test_session: Session):
    """Test that scores are normalized properly."""
    # Create signals with extreme sentiments
    create_test_signal(test_session, "AAPL", 1.0, days_ago=0)
    create_test_signal(test_session, "AAPL", -1.0, days_ago=1)

    score_dict = compute_composite_score(test_session, "AAPL")

    # Composite should be normalized
    assert -1 <= score_dict["composite_score"] <= 1
    assert -1 <= score_dict["sentiment_trend"] <= 1
    assert 0 <= score_dict["recency_weight"] <= 1
    assert 0 <= score_dict["mention_volume"] <= 1
