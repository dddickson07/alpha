"""Deduplication logic for signals."""

import hashlib
import logging
import re
from datetime import datetime, timedelta, timezone

from Levenshtein import ratio
from sqlalchemy.orm import Session

from alpha.config import config
from alpha.models import DedupLog, Signal

logger = logging.getLogger(__name__)


def compute_fuzzy_hash(text: str) -> str:
    """
    Compute a hash of normalized text for fuzzy matching.

    Normalizes by:
    - Converting to lowercase
    - Removing URLs
    - Removing extra whitespace
    """
    if not text:
        return ""

    # Remove URLs
    text_no_urls = re.sub(r"https?://\S+", "", text)

    # Normalize whitespace
    normalized = " ".join(text_no_urls.lower().split())

    # Truncate to avoid huge hashes
    normalized = normalized[:500]

    return hashlib.sha256(normalized.encode()).hexdigest()


def is_duplicate_url(
    session: Session, ticker: str, url: str, lookback_days: int = 90
) -> tuple[bool, int | None]:
    """
    Check if URL already exists for this ticker (exact match).

    Args:
        session: Database session
        ticker: Stock ticker
        url: URL to check
        lookback_days: Only check signals from last N days

    Returns:
        (is_duplicate, existing_signal_id)
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    existing = (
        session.query(Signal)
        .filter(
            Signal.ticker == ticker,
            Signal.url == url,
            Signal.published_at >= cutoff,
        )
        .first()
    )
    if existing:
        return True, existing.id
    return False, None


def is_duplicate_fuzzy(
    session: Session,
    ticker: str,
    text: str,
    threshold: float = 0.95,
    lookback_days: int = 90,
) -> tuple[bool, int | None]:
    """
    Check if similar text already exists for this ticker (fuzzy match).

    Uses Levenshtein distance on normalized text.

    Args:
        session: Database session
        ticker: Stock ticker
        text: Text to check
        threshold: Similarity threshold (0 to 1)
        lookback_days: Only check signals from last N days

    Returns:
        (is_duplicate, existing_signal_id)
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    recent_signals = (
        session.query(Signal)
        .filter(
            Signal.ticker == ticker,
            Signal.published_at >= cutoff,
        )
        .all()
    )

    input_hash = compute_fuzzy_hash(text)
    for signal in recent_signals:
        # Compare normalized text
        similarity = ratio(input_hash, signal.dedup_hash or "")
        if similarity >= threshold:
            logger.debug(
                f"Fuzzy match found for {ticker}: {similarity:.2%} "
                f"vs signal {signal.id}"
            )
            return True, signal.id

    return False, None


def deduplicate_signal(
    session: Session,
    ticker: str,
    url: str,
    text: str,
) -> tuple[bool, int | None]:
    """
    Check if signal is duplicate by URL then fuzzy text.

    Args:
        session: Database session
        ticker: Stock ticker
        url: Signal URL
        text: Signal text (title + snippet)

    Returns:
        (is_duplicate, existing_signal_id_if_dup)
    """
    # Check exact URL match first
    is_dup_url, dup_id = is_duplicate_url(session, ticker, url)
    if is_dup_url:
        DedupLog.create(
            session=session,
            ticker=ticker,
            url=url,
            source="unknown",
            method="exact_url",
            duplicate_of=dup_id,
        )
        return True, dup_id

    # Check fuzzy text match
    is_dup_fuzzy, dup_id = is_duplicate_fuzzy(
        session, ticker, text, threshold=config.FUZZY_MATCH_THRESHOLD
    )
    if is_dup_fuzzy:
        DedupLog.create(
            session=session,
            ticker=ticker,
            url=url,
            source="unknown",
            method="fuzzy_text",
            duplicate_of=dup_id,
        )
        return True, dup_id

    return False, None


def log_dedup(
    session: Session,
    ticker: str,
    url: str,
    source: str,
    method: str,
    duplicate_of: int | None = None,
) -> None:
    """Log a deduplication attempt."""
    log_entry = DedupLog(
        ticker=ticker,
        url=url,
        source=source,
        dedup_method=method,
        duplicate_of_id=duplicate_of,
    )
    session.add(log_entry)
    session.flush()  # Use flush instead of commit to allow batching
