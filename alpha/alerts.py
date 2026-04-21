"""Alert logic for score changes."""

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from alpha.models import Alert, StockScore

logger = logging.getLogger(__name__)


def check_and_create_alerts(
    session: Session,
    ticker: str,
    new_score: float,
    threshold: float = 0.2,
) -> Alert | None:
    """
    Check if ticker's score changed significantly and create alert if threshold exceeded.

    Args:
        session: Database session
        ticker: Stock ticker
        new_score: New composite score
        threshold: Alert threshold (default 0.2 = 20% change)

    Returns:
        Alert object if created, None otherwise
    """
    # Get previous score (last one before now)
    cutoff = datetime.now(timezone.utc) - timedelta(days=1)

    previous_score_row = (
        session.query(StockScore)
        .filter(StockScore.ticker == ticker)
        .filter(StockScore.score_date < cutoff)
        .order_by(StockScore.score_date.desc())
        .first()
    )

    if not previous_score_row:
        # No previous score to compare
        return None

    previous_score = previous_score_row.composite_score
    score_change = new_score - previous_score

    # Check if change exceeds threshold
    if abs(score_change) > threshold:
        direction = "increased" if score_change > 0 else "decreased"
        change_pct = (score_change / abs(previous_score)) * 100 if previous_score != 0 else 0

        message = (
            f"{ticker} composite score {direction} by {abs(score_change):.3f} "
            f"({change_pct:+.1f}%) from {previous_score:.3f} to {new_score:.3f}"
        )

        alert = Alert(
            ticker=ticker,
            message=message,
            score_change=score_change,
            previous_score=previous_score,
            new_score=new_score,
            seen=0,
        )

        session.add(alert)
        session.commit()

        logger.info(f"Alert created: {message}")
        return alert

    return None


def get_unseen_alerts(session: Session) -> list[Alert]:
    """Get all unseen alerts, sorted by recency."""
    return (
        session.query(Alert)
        .filter(Alert.seen == 0)
        .order_by(Alert.created_at.desc())
        .all()
    )


def mark_alert_seen(session: Session, alert_id: int) -> bool:
    """Mark an alert as seen. Returns True if successful."""
    alert = session.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        return False

    alert.seen = 1
    session.commit()
    return True


def delete_old_alerts(session: Session, days: int = 30) -> int:
    """Delete alerts older than N days. Returns count deleted."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    count = session.query(Alert).filter(Alert.created_at < cutoff).delete()
    session.commit()

    return count
