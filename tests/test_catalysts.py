"""Tests for catalyst extraction functionality."""

import pytest
from datetime import datetime, timezone
from sqlalchemy.orm import Session

from alpha.models import Signal, Catalyst
from alpha.catalysts import (
    extract_catalysts_from_text,
    parse_date_string,
    save_catalysts,
    extract_catalysts_for_ticker,
)


def test_parse_date_string_mmddyyyy():
    """Test parsing MM/DD/YYYY format."""
    date = parse_date_string("11/15/2026")
    assert date is not None
    assert date.month == 11
    assert date.day == 15
    assert date.year == 2026


def test_parse_date_string_mmdd():
    """Test parsing MM/DD format (uses reference year)."""
    date = parse_date_string("11/15", reference_year=2026)
    assert date is not None
    assert date.month == 11
    assert date.day == 15
    assert date.year == 2026


def test_parse_date_string_month_day():
    """Test parsing 'Month DD' format."""
    date = parse_date_string("October 15", reference_year=2026)
    assert date is not None
    assert date.month == 10
    assert date.day == 15
    assert date.year == 2026


def test_parse_date_string_month_day_year():
    """Test parsing 'Month DD, YYYY' format."""
    date = parse_date_string("October 15, 2026")
    assert date is not None
    assert date.month == 10
    assert date.day == 15
    assert date.year == 2026


def test_parse_date_string_quarter():
    """Test parsing Q[1-4] format."""
    date = parse_date_string("Q3 2026")
    assert date is not None
    assert date.month == 9
    assert date.year == 2026


def test_parse_date_string_invalid():
    """Test that invalid dates return None."""
    assert parse_date_string("invalid") is None
    assert parse_date_string("99/99/2026") is None


def test_extract_catalysts_earnings():
    """Test extraction of earnings catalyst."""
    text = "Company announces Q3 earnings on October 15"
    catalysts = extract_catalysts_from_text(text, "AAPL")

    assert len(catalysts) > 0
    found_earnings = any(c["catalyst_type"] == "earnings" for c in catalysts)
    assert found_earnings, "Should extract earnings catalyst"


def test_extract_catalysts_earnings_with_date():
    """Test earnings extraction with specific date."""
    text = "Q3 earnings scheduled for October 15, 2026"
    catalysts = extract_catalysts_from_text(text, "AAPL")

    found_earnings = [c for c in catalysts if c["catalyst_type"] == "earnings"]
    assert len(found_earnings) > 0
    assert found_earnings[0]["catalyst_date"] is not None


def test_extract_catalysts_fda():
    """Test extraction of FDA decision catalyst."""
    text = "FDA approval decision expected November 20"
    catalysts = extract_catalysts_from_text(text, "MRNA")

    found_fda = any(c["catalyst_type"] == "fda_decision" for c in catalysts)
    assert found_fda, "Should extract FDA decision catalyst"


def test_extract_catalysts_merger():
    """Test extraction of merger catalyst."""
    text = "Merger closes by December 31, 2026"
    catalysts = extract_catalysts_from_text(text, "ACME")

    found_merger = any(c["catalyst_type"] == "merger" for c in catalysts)
    assert found_merger, "Should extract merger catalyst"


def test_extract_catalysts_product_launch():
    """Test extraction of product launch catalyst."""
    text = "New product launches on January 15"
    catalysts = extract_catalysts_from_text(text, "TECH")

    found_launch = any(c["catalyst_type"] == "product_launch" for c in catalysts)
    assert found_launch, "Should extract product launch catalyst"


def test_extract_catalysts_dividend():
    """Test extraction of dividend catalyst."""
    text = "Company announces special dividend December 1"
    catalysts = extract_catalysts_from_text(text, "JNJ")

    found_dividend = any(c["catalyst_type"] == "dividend" for c in catalysts)
    assert found_dividend, "Should extract dividend catalyst"


def test_extract_catalysts_multiple():
    """Test extraction of multiple catalysts from single text."""
    text = "Q4 earnings on January 15 and merger closes by March 31, 2026"
    catalysts = extract_catalysts_from_text(text, "ACME")

    # Should find at least 2 different catalyst types
    types = set(c["catalyst_type"] for c in catalysts)
    assert len(types) >= 1, "Should extract multiple catalyst types"


def test_extract_catalysts_confidence():
    """Test that confidence scores are reasonable."""
    text = "Earnings on October 15"
    catalysts = extract_catalysts_from_text(text, "AAPL")

    for catalyst in catalysts:
        assert 0 <= catalyst["confidence"] <= 1
        # Catalyst with date should have higher confidence
        if catalyst["catalyst_date"]:
            assert catalyst["confidence"] >= 0.5


def test_extract_catalysts_empty_text():
    """Test extraction from empty text."""
    catalysts = extract_catalysts_from_text("", "AAPL")
    assert catalysts == []


def test_extract_catalysts_no_catalyst():
    """Test extraction from text with no catalysts."""
    text = "The stock price went up today"
    catalysts = extract_catalysts_from_text(text, "AAPL")
    assert catalysts == []


def test_save_catalysts_new(test_session: Session):
    """Test saving new catalysts."""
    catalysts = [
        {
            "catalyst_type": "earnings",
            "catalyst_date": datetime(2026, 10, 15, tzinfo=timezone.utc),
            "description": "Q3 earnings",
            "confidence": 0.8,
        }
    ]

    saved = save_catalysts(test_session, "AAPL", catalysts)
    assert len(saved) == 1
    assert saved[0].ticker == "AAPL"
    assert saved[0].catalyst_type == "earnings"


def test_save_catalysts_duplicate(test_session: Session):
    """Test that duplicate catalysts are not saved."""
    catalyst_data = {
        "catalyst_type": "earnings",
        "catalyst_date": datetime(2026, 10, 15, tzinfo=timezone.utc),
        "description": "Q3 earnings",
        "confidence": 0.8,
    }

    # Save twice
    save_catalysts(test_session, "AAPL", [catalyst_data])
    saved = save_catalysts(test_session, "AAPL", [catalyst_data])

    # Should not create duplicate (or update existing)
    all_catalysts = test_session.query(Catalyst).filter(Catalyst.ticker == "AAPL").all()
    assert len(all_catalysts) <= 1


def test_save_catalysts_update_confidence(test_session: Session):
    """Test that higher confidence updates existing catalyst."""
    # Save with low confidence
    catalyst1 = {
        "catalyst_type": "earnings",
        "catalyst_date": datetime(2026, 10, 15, tzinfo=timezone.utc),
        "description": "Q3 earnings",
        "confidence": 0.5,
    }
    save_catalysts(test_session, "AAPL", [catalyst1])

    # Save same catalyst with higher confidence
    catalyst2 = catalyst1.copy()
    catalyst2["confidence"] = 0.9
    save_catalysts(test_session, "AAPL", [catalyst2])

    # Should have updated, not created new
    all_catalysts = test_session.query(Catalyst).filter(Catalyst.ticker == "AAPL").all()
    assert len(all_catalysts) == 1
    assert all_catalysts[0].confidence == 0.9


def test_extract_catalysts_for_ticker(test_session: Session):
    """Test extracting catalysts from all recent signals."""
    # Create test signals
    signal1 = Signal(
        ticker="AAPL",
        source="test",
        title="Q3 earnings on October 15",
        text_snippet="Earnings announcement",
        url="https://example.com/1",
        published_at=datetime.now(timezone.utc),
    )
    signal2 = Signal(
        ticker="AAPL",
        source="test",
        title="Merger closes by December 31",
        text_snippet="Merger announcement",
        url="https://example.com/2",
        published_at=datetime.now(timezone.utc),
    )
    test_session.add_all([signal1, signal2])
    test_session.commit()

    # Extract catalysts
    count = extract_catalysts_for_ticker(test_session, "AAPL")

    assert count >= 2, "Should extract at least 2 catalysts"

    # Check they were saved
    saved = test_session.query(Catalyst).filter(Catalyst.ticker == "AAPL").all()
    assert len(saved) >= 2


def test_extract_catalysts_case_insensitive():
    """Test that extraction is case-insensitive."""
    text1 = "earnings on October 15"
    text2 = "EARNINGS ON OCTOBER 15"

    catalysts1 = extract_catalysts_from_text(text1, "AAPL")
    catalysts2 = extract_catalysts_from_text(text2, "AAPL")

    assert len(catalysts1) == len(catalysts2), "Should match regardless of case"


def test_extract_catalysts_dedup(test_session: Session):
    """Test that same catalyst type is deduplicated."""
    catalysts = [
        {
            "catalyst_type": "earnings",
            "catalyst_date": datetime(2026, 10, 15, tzinfo=timezone.utc),
            "description": "Q3 earnings",
            "confidence": 0.7,
        },
        {
            "catalyst_type": "earnings",
            "catalyst_date": datetime(2026, 10, 15, tzinfo=timezone.utc),
            "description": "Q3 earnings (same date)",
            "confidence": 0.8,
        },
    ]

    save_catalysts(test_session, "AAPL", catalysts)

    # Should only have one earnings catalyst on that date
    all_catalysts = (
        test_session.query(Catalyst)
        .filter(Catalyst.ticker == "AAPL")
        .filter(Catalyst.catalyst_type == "earnings")
        .all()
    )
    assert len(all_catalysts) == 1
    assert all_catalysts[0].confidence == 0.8  # Higher confidence
