"""CSV export functionality for signals and scores."""

import csv
import io
import logging
from datetime import datetime, timedelta, timezone
from typing import BinaryIO, Optional

from sqlalchemy.orm import Session

from alpha.models import Signal, StockScore

logger = logging.getLogger(__name__)


def export_signals_csv(
    session: Session,
    output: BinaryIO,
    ticker: Optional[str] = None,
    days: int = 30,
) -> int:
    """
    Export signals to CSV format.

    Args:
        session: Database session
        output: Binary file-like object to write CSV
        ticker: Optional ticker filter
        days: Days of lookback (default 30)

    Returns:
        Number of signals exported
    """
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

    query = session.query(Signal).filter(Signal.published_at >= cutoff_date)

    if ticker:
        query = query.filter(Signal.ticker == ticker.upper())

    signals = query.order_by(Signal.published_at.desc()).all()

    # Write CSV with UTF-8 encoding
    text_wrapper = io.TextIOWrapper(output, encoding="utf-8", newline="")
    writer = csv.writer(text_wrapper)

    # Header row
    writer.writerow(
        [
            "id",
            "ticker",
            "source",
            "title",
            "text_snippet",
            "url",
            "sentiment_score",
            "published_at",
            "created_at",
        ]
    )

    # Data rows
    for signal in signals:
        writer.writerow(
            [
                signal.id,
                signal.ticker,
                signal.source,
                signal.title,
                signal.text_snippet or "",
                signal.url,
                signal.sentiment_score or "",
                signal.published_at.isoformat() if signal.published_at else "",
                signal.created_at.isoformat() if signal.created_at else "",
            ]
        )

    text_wrapper.flush()
    text_wrapper.detach()  # Release BytesIO without closing it
    return len(signals)


def export_scores_csv(
    session: Session,
    output: BinaryIO,
    limit: int = 100,
) -> int:
    """
    Export composite scores to CSV format.

    Args:
        session: Database session
        output: Binary file-like object to write CSV
        limit: Maximum number of scores to export (default 100)

    Returns:
        Number of scores exported
    """
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=1)

    scores = (
        session.query(StockScore)
        .filter(StockScore.score_date >= cutoff_date)
        .order_by(StockScore.composite_score.desc())
        .limit(limit)
        .all()
    )

    # Write CSV with UTF-8 encoding
    text_wrapper = io.TextIOWrapper(output, encoding="utf-8", newline="")
    writer = csv.writer(text_wrapper)

    # Header row
    writer.writerow(
        [
            "id",
            "ticker",
            "composite_score",
            "sentiment_trend",
            "recency_weight",
            "mention_volume",
            "signal_count",
            "score_date",
            "computed_at",
        ]
    )

    # Data rows
    for score in scores:
        writer.writerow(
            [
                score.id,
                score.ticker,
                score.composite_score,
                score.sentiment_trend or "",
                score.recency_weight or "",
                score.mention_volume or "",
                score.signal_count or "",
                score.score_date.isoformat() if score.score_date else "",
                score.computed_at.isoformat() if score.computed_at else "",
            ]
        )

    text_wrapper.flush()
    text_wrapper.detach()  # Release BytesIO without closing it
    return len(scores)
