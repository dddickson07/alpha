"""Tests for sentiment scoring."""

import pytest

from alpha.sentiment import compute_sentiment


def test_bullish_sentiment():
    """Test detection of bullish keywords."""
    text = "Apple stock beat expectations and surged in trading"
    score = compute_sentiment(text)
    assert score > 0, "Bullish text should have positive sentiment"


def test_bearish_sentiment():
    """Test detection of bearish keywords."""
    text = "Tesla stock missed earnings and crashed in trading"
    score = compute_sentiment(text)
    assert score < 0, "Bearish text should have negative sentiment"


def test_neutral_sentiment():
    """Test neutral text."""
    text = "The company announced quarterly results"
    score = compute_sentiment(text)
    assert score == 0.0, "Neutral text should have zero sentiment"


def test_empty_text():
    """Test empty or None text."""
    assert compute_sentiment("") == 0.0
    assert compute_sentiment(None) == 0.0


def test_mixed_sentiment():
    """Test mixed bullish and bearish keywords."""
    text = "Beat expectations but faced challenges"
    score = compute_sentiment(text)
    assert -1 <= score <= 1, "Score should be normalized to [-1, 1]"


def test_score_normalization():
    """Test that score is always in [-1, 1]."""
    test_cases = [
        "beat beat beat beat",
        "miss miss miss miss",
        "beat miss beat miss beat",
    ]
    for text in test_cases:
        score = compute_sentiment(text)
        assert -1 <= score <= 1, f"Score out of range for: {text}"
