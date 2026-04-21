"""Composite scoring logic for stocks based on signals."""

import logging
from datetime import datetime, timedelta, timezone
from math import exp

from sqlalchemy import func
from sqlalchemy.orm import Session

from alpha.config import universe_config
from alpha.models import Signal, StockScore

logger = logging.getLogger(__name__)


def compute_sentiment_trend(session: Session, ticker: str, window_size: int = 10) -> float:
    """
    Compute sentiment trend as the slope of sentiment_score over last N signals.

    Args:
        session: Database session
        ticker: Stock ticker
        window_size: Number of recent signals to analyze

    Returns:
        Trend score: positive = bullish trend, negative = bearish trend, 0 = flat
    """
    if universe_config is None:
        window_size = 10
    else:
        window_size = universe_config.sentiment.window_size_signals

    # Fetch recent signals ordered by published_at
    recent_signals = (
        session.query(Signal)
        .filter(Signal.ticker == ticker)
        .order_by(Signal.published_at.desc())
        .limit(window_size)
        .all()
    )

    if len(recent_signals) < 2:
        # Not enough signals to compute trend
        if universe_config is None:
            return 0.0
        return universe_config.sentiment.default_trend

    # Reverse to chronological order
    recent_signals = list(reversed(recent_signals))

    # Simple linear regression: slope of sentiment over time
    sentiments = [s.sentiment_score or 0.0 for s in recent_signals]

    # Handle naive and aware datetimes
    base_time = recent_signals[0].published_at
    if base_time.tzinfo is None:
        base_time = base_time.replace(tzinfo=timezone.utc)

    times = []
    for s in recent_signals:
        pub_time = s.published_at
        if pub_time.tzinfo is None:
            pub_time = pub_time.replace(tzinfo=timezone.utc)
        times.append((pub_time - base_time).total_seconds())

    n = len(sentiments)
    sum_xy = sum(t * s for t, s in zip(times, sentiments))
    sum_x = sum(times)
    sum_y = sum(sentiments)
    sum_x2 = sum(t * t for t in times)

    denominator = n * sum_x2 - sum_x * sum_x
    if denominator == 0:
        return 0.0

    slope = (n * sum_xy - sum_x * sum_y) / denominator

    # Normalize slope to [-1, 1] range (trend over 30 days max)
    # If slope is very steep, cap it
    return max(-1.0, min(1.0, slope))


def compute_recency_weight(session: Session, ticker: str) -> float:
    """
    Compute recency weight as exponential decay of signal ages.

    Recent signals (days old) weight heavily; old signals decay exponentially.

    Args:
        session: Database session
        ticker: Stock ticker

    Returns:
        Normalized recency weight [0, 1]
    """
    if universe_config is None:
        decay_rate = 0.05
    else:
        decay_rate = universe_config.recency.decay_rate

    # Fetch all signals in scoring window
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=30)
    signals = (
        session.query(Signal)
        .filter(Signal.ticker == ticker)
        .filter(Signal.published_at >= cutoff_date)
        .all()
    )

    if not signals:
        return 0.0

    # Compute exponential weights
    now = datetime.now(timezone.utc)
    weights = []
    for signal in signals:
        # Handle both naive and aware datetimes
        published = signal.published_at
        if published.tzinfo is None:
            published = published.replace(tzinfo=timezone.utc)
        age_days = (now - published).total_seconds() / 86400
        weight = exp(-decay_rate * age_days)
        weights.append(weight)

    avg_weight = sum(weights) / len(weights) if weights else 0.0
    return avg_weight


def compute_mention_volume(session: Session, ticker: str, days: int = 30) -> int:
    """
    Count signals for ticker in the last N days.

    Args:
        session: Database session
        ticker: Stock ticker
        days: Lookback period

    Returns:
        Signal count
    """
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
    count = (
        session.query(func.count(Signal.id))
        .filter(Signal.ticker == ticker)
        .filter(Signal.published_at >= cutoff_date)
        .scalar()
    )
    return count or 0


def compute_composite_score(
    session: Session,
    ticker: str,
    sentiment_weight: float = 0.4,
    recency_weight: float = 0.3,
    volume_weight: float = 0.3,
) -> dict:
    """
    Compute composite score for a ticker.

    Uses configurable weights to blend:
    - sentiment_trend: slope of sentiment over recent signals
    - recency_weight: exponential decay of signal ages
    - mention_volume: signal count in rolling window

    Args:
        session: Database session
        ticker: Stock ticker
        sentiment_weight: Weight for sentiment trend (default from config)
        recency_weight: Weight for recency (default from config)
        volume_weight: Weight for mention volume (default from config)

    Returns:
        Dict with composite_score and component scores
    """
    # Use configured weights if available
    if universe_config is not None:
        sentiment_weight = universe_config.scoring.sentiment_trend_weight
        recency_weight = universe_config.scoring.recency_weight
        volume_weight = universe_config.scoring.mention_volume_weight

    # Compute components
    sentiment_trend = compute_sentiment_trend(session, ticker)
    recency = compute_recency_weight(session, ticker)
    volume = compute_mention_volume(session, ticker)

    # Normalize volume to [0, 1]
    if universe_config is None:
        volume_scale = 20
    else:
        volume_scale = universe_config.mention_volume.scale

    volume_normalized = min(volume / volume_scale, 1.0)

    # Weighted composite
    composite = (
        sentiment_weight * sentiment_trend
        + recency_weight * recency
        + volume_weight * volume_normalized
    )

    return {
        "composite_score": composite,
        "sentiment_trend": sentiment_trend,
        "recency_weight": recency,
        "mention_volume": volume_normalized,
        "signal_count": volume,
    }


def save_stock_score(session: Session, ticker: str, score_date: datetime = None, **score_dict) -> StockScore:
    """
    Save computed score to database.

    Args:
        session: Database session
        ticker: Stock ticker
        score_date: Date for the score (defaults to today)
        **score_dict: Result dict from compute_composite_score()

    Returns:
        Saved StockScore object
    """
    if score_date is None:
        score_date = datetime.now(timezone.utc)

    stock_score = StockScore(
        ticker=ticker,
        score_date=score_date,
        composite_score=score_dict.get("composite_score", 0.0),
        sentiment_trend=score_dict.get("sentiment_trend"),
        recency_weight=score_dict.get("recency_weight"),
        mention_volume=score_dict.get("mention_volume"),
        signal_count=score_dict.get("signal_count"),
    )

    session.add(stock_score)
    session.commit()

    return stock_score


def get_top_scores(session: Session, limit: int = 20, days_lookback: int = 1) -> list[tuple[str, float]]:
    """
    Fetch top-ranked tickers by recent composite score.

    Args:
        session: Database session
        limit: Number of results
        days_lookback: How recent the scores must be (default 1 day)

    Returns:
        List of (ticker, score) tuples, sorted by score descending
    """
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_lookback)

    results = (
        session.query(
            StockScore.ticker,
            func.max(StockScore.composite_score).label("max_score"),
        )
        .filter(StockScore.score_date >= cutoff_date)
        .group_by(StockScore.ticker)
        .order_by(func.max(StockScore.composite_score).desc())
        .limit(limit)
        .all()
    )

    return [(ticker, score) for ticker, score in results]
