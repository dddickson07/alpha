"""Tests for deduplication logic."""

import pytest
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from alpha.dedup import deduplicate_signal, compute_fuzzy_hash, is_duplicate_url
from alpha.models import Base, Signal


@pytest.fixture
def test_db():
    """Create an in-memory SQLite database for testing."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


def test_fuzzy_hash_computation():
    """Test fuzzy hash computation."""
    text1 = "Apple stock beats expectations"
    text2 = "APPLE STOCK BEATS EXPECTATIONS"  # Same but uppercase

    hash1 = compute_fuzzy_hash(text1)
    hash2 = compute_fuzzy_hash(text2)

    # Hashes should be consistent
    assert hash1 == hash2, "Case differences should normalize to same hash"


def test_fuzzy_hash_url_removal():
    """Test that URLs are removed during hashing."""
    text1 = "Check this https://example.com/article for details"
    text2 = "Check this for details"

    hash1 = compute_fuzzy_hash(text1)
    hash2 = compute_fuzzy_hash(text2)

    assert hash1 == hash2, "URLs should be removed during normalization"


def test_exact_url_duplicate_detection(test_db):
    """Test exact URL duplicate detection."""
    # Add first signal
    signal1 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple News",
        url="https://example.com/apple-news",
        published_at=datetime.now(timezone.utc),
    )
    test_db.add(signal1)
    test_db.commit()

    # Check for duplicate
    is_dup, dup_id = is_duplicate_url(test_db, "AAPL", "https://example.com/apple-news")
    assert is_dup, "Exact URL should be detected as duplicate"
    assert dup_id == signal1.id


def test_exact_url_not_duplicate_different_ticker(test_db):
    """Test that same URL for different ticker is not a duplicate."""
    signal1 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple News",
        url="https://example.com/apple-news",
        published_at=datetime.now(timezone.utc),
    )
    test_db.add(signal1)
    test_db.commit()

    # Check for duplicate with different ticker
    is_dup, dup_id = is_duplicate_url(test_db, "MSFT", "https://example.com/apple-news")
    assert not is_dup, "Same URL for different ticker should not be duplicate"


def test_dedup_pipeline(test_db):
    """Test full deduplication pipeline."""
    signal1 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple Beats Earnings",
        url="https://example.com/aapl-1",
        published_at=datetime.now(timezone.utc),
    )
    test_db.add(signal1)
    test_db.commit()

    # Try to add same URL
    is_dup, dup_id = deduplicate_signal(
        test_db,
        "AAPL",
        "https://example.com/aapl-1",
        "Apple Beats Earnings"
    )
    assert is_dup, "Exact URL duplicate should be detected"
    assert dup_id == signal1.id
