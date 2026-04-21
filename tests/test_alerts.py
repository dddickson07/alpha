"""Tests for alert functionality."""

from datetime import datetime, timedelta, timezone

import pytest

from alpha.alerts import check_and_create_alerts, get_unseen_alerts, mark_alert_seen, delete_old_alerts
from alpha.models import Alert, StockScore


def test_create_alert_on_threshold(test_session):
    """Test that alert is created when score change exceeds threshold."""
    ticker = "AAPL"

    # Create previous score (2 days ago, so it's outside the 1-day cutoff)
    old_score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc) - timedelta(days=2),
        composite_score=0.5,
        signal_count=10,
    )

    test_session.add(old_score)
    test_session.commit()

    # Check and create alert with 30% increase
    alert = check_and_create_alerts(test_session, ticker, new_score=0.8, threshold=0.2)

    assert alert is not None
    assert alert.ticker == ticker
    assert abs(alert.score_change - 0.3) < 0.001
    assert alert.previous_score == 0.5
    assert alert.new_score == 0.8
    assert alert.seen == 0


def test_no_alert_below_threshold(test_session):
    """Test that no alert is created if change is below threshold."""
    ticker = "TSLA"

    old_score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc) - timedelta(days=2),
        composite_score=0.5,
        signal_count=10,
    )

    test_session.add(old_score)
    test_session.commit()

    # Change of 0.05 is below default threshold of 0.2
    alert = check_and_create_alerts(test_session, ticker, new_score=0.55, threshold=0.2)

    assert alert is None


def test_no_alert_when_no_previous_score(test_session):
    """Test that no alert is created if there is no previous score to compare."""
    alert = check_and_create_alerts(test_session, "NVDA", new_score=0.7, threshold=0.2)
    assert alert is None


def test_alert_created_for_decrease(test_session):
    """Test that alert is created for a significant decrease too."""
    ticker = "AMD"

    old_score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc) - timedelta(days=2),
        composite_score=0.8,
        signal_count=5,
    )
    test_session.add(old_score)
    test_session.commit()

    alert = check_and_create_alerts(test_session, ticker, new_score=0.5, threshold=0.2)

    assert alert is not None
    assert alert.score_change < 0  # Negative change
    assert "decreased" in alert.message


def test_get_unseen_alerts(test_session):
    """Test retrieving unseen alerts."""
    alert1 = Alert(
        ticker="AAPL",
        message="Score increased",
        score_change=0.2,
        seen=0,
    )
    alert2 = Alert(
        ticker="TSLA",
        message="Score decreased",
        score_change=-0.15,
        seen=1,
    )
    alert3 = Alert(
        ticker="NVDA",
        message="Score increased",
        score_change=0.1,
        seen=0,
    )

    test_session.add_all([alert1, alert2, alert3])
    test_session.commit()

    unseen = get_unseen_alerts(test_session)

    assert len(unseen) == 2
    assert all(a.seen == 0 for a in unseen)
    assert {a.ticker for a in unseen} == {"AAPL", "NVDA"}


def test_mark_alert_seen(test_session):
    """Test marking an alert as seen."""
    alert = Alert(
        ticker="AAPL",
        message="Test alert",
        score_change=0.2,
        seen=0,
    )

    test_session.add(alert)
    test_session.commit()

    alert_id = alert.id

    result = mark_alert_seen(test_session, alert_id)

    assert result is True

    updated = test_session.query(Alert).filter(Alert.id == alert_id).first()
    assert updated.seen == 1


def test_mark_alert_seen_nonexistent(test_session):
    """Test marking nonexistent alert returns False."""
    result = mark_alert_seen(test_session, 99999)
    assert result is False


def test_delete_old_alerts(test_session):
    """Test deleting old alerts."""
    recent = Alert(
        ticker="AAPL",
        message="Recent",
        score_change=0.2,
        created_at=datetime.now(timezone.utc),
    )

    old = Alert(
        ticker="TSLA",
        message="Old",
        score_change=0.1,
        created_at=datetime.now(timezone.utc) - timedelta(days=45),
    )

    test_session.add_all([recent, old])
    test_session.commit()

    count = delete_old_alerts(test_session, days=30)

    assert count == 1

    remaining = test_session.query(Alert).all()
    assert len(remaining) == 1
    assert remaining[0].ticker == "AAPL"


def test_alert_message_format(test_session):
    """Test the format of alert messages."""
    ticker = "MSFT"

    old_score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc) - timedelta(days=2),
        composite_score=0.4,
        signal_count=5,
    )
    test_session.add(old_score)
    test_session.commit()

    alert = check_and_create_alerts(test_session, ticker, new_score=0.7, threshold=0.2)

    assert alert is not None
    assert ticker in alert.message
    assert "increased" in alert.message
    # Should contain old and new score values
    assert "0.400" in alert.message or "0.4" in alert.message


def test_alert_threshold_boundary(test_session):
    """Test alert exactly at threshold boundary is not triggered."""
    ticker = "GOOG"

    old_score = StockScore(
        ticker=ticker,
        score_date=datetime.now(timezone.utc) - timedelta(days=2),
        composite_score=0.5,
        signal_count=5,
    )
    test_session.add(old_score)
    test_session.commit()

    # Exactly at threshold (not strictly greater)
    alert = check_and_create_alerts(test_session, ticker, new_score=0.7, threshold=0.2)

    # 0.7 - 0.5 = 0.2 which is NOT > 0.2, so no alert
    assert alert is None
