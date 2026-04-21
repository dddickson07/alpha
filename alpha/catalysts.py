"""Catalyst extraction from signal text using regex and simple NER."""

import logging
import re
from datetime import datetime, timezone, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from alpha.models import Catalyst, Signal

logger = logging.getLogger(__name__)

# Catalyst type keywords and regex patterns
CATALYST_PATTERNS = {
    "earnings": {
        "keywords": ["earnings", "q1", "q2", "q3", "q4", "quarterly results", "quarterly earnings"],
        "patterns": [
            r"(\w+\s+\d{1,2})\s+earnings",  # "Q3 earnings"
            r"earnings\s+(?:on|scheduled for|expected)\s+(\w+\s+\d{1,2})",
            r"(\d{1,2}/\d{1,2}(?:/\d{4})?).*earnings",
        ],
    },
    "fda_decision": {
        "keywords": ["fda", "approval", "faers", "clinical trial"],
        "patterns": [
            r"fda\s+(?:approval|decision|ruling).*?(\w+\s+\d{1,2}|\d{1,2}/\d{1,2})",
            r"(?:approval|decision)\s+expected\s+(\w+\s+\d{1,2}|\d{1,2}/\d{1,2})",
            r"(?:fda|regulatory)\s+(?:decision|ruling)\s+on\s+(\w+\s+\d{1,2})",
        ],
    },
    "merger": {
        "keywords": ["merger", "acquisition", "acquire", "combines", "deal"],
        "patterns": [
            r"merger\s+(?:closes|closes on|expected|scheduled for|by)\s+(\w+\s+\d{1,2}(?:\s*,?\s*\d{4})?|\d{1,2}/\d{1,2}(?:/\d{4})?)",
            r"(?:expected|set)\s+to\s+close\s+(?:by|on)?\s*(\w+\s+\d{1,2}(?:\s*,?\s*\d{4})?|\d{1,2}/\d{1,2}(?:/\d{4})?)",
            r"closes?\s+(?:on|by)\s+(\w+\s+\d{1,2}(?:\s*,?\s*\d{4})?|\d{1,2}/\d{1,2}(?:/\d{4})?)",
        ],
    },
    "product_launch": {
        "keywords": ["launch", "release", "new product", "launches"],
        "patterns": [
            r"(?:product|service)\s+(?:launches?|releases?)\s+(?:on|in)\s+(\w+\s+\d{1,2})",
            r"(?:launches?|launches?)\s+(?:on|by)\s+(\w+\s+\d{1,2})",
        ],
    },
    "dividend": {
        "keywords": ["dividend", "dividend announcement", "special dividend"],
        "patterns": [
            r"(?:special\s+)?dividend.*?(\w+\s+\d{1,2}|\d{1,2}/\d{1,2})",
            r"(?:announces?|announces?)\s+(?:special\s+)?dividend",
        ],
    },
    "earnings_call": {
        "keywords": ["earnings call", "conference call", "call"],
        "patterns": [
            r"(?:earnings\s+)?(?:call|conference call)\s+(?:on|scheduled for)\s+(\w+\s+\d{1,2})",
        ],
    },
}

# Month abbreviations and names
MONTH_MAP = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


def parse_date_string(date_str: str, reference_year: Optional[int] = None) -> Optional[datetime]:
    """
    Parse date strings like "October 15", "Q3 2026", "11/15/2026".

    Args:
        date_str: Date string to parse
        reference_year: Year to use if not in date_str (defaults to current year)

    Returns:
        Parsed datetime in UTC, or None if parsing fails
    """
    if reference_year is None:
        reference_year = datetime.now(timezone.utc).year

    date_str = date_str.strip()

    # Try MM/DD/YYYY format
    match = re.match(r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", date_str)
    if match:
        month, day, year = match.groups()
        year = int(year) if year else reference_year
        try:
            return datetime(int(year), int(month), int(day), tzinfo=timezone.utc)
        except ValueError:
            return None

    # Try "Month DD" or "Month DD, YYYY" format
    match = re.match(r"(\w+)\s+(\d{1,2})(?:\s*,?\s*(\d{4}))?", date_str)
    if match:
        month_str, day, year = match.groups()
        month_num = MONTH_MAP.get(month_str.lower())
        if month_num:
            year = int(year) if year else reference_year
            try:
                return datetime(year, month_num, int(day), tzinfo=timezone.utc)
            except ValueError:
                return None

    # Try "Q[1-4] YYYY" format (use last day of quarter)
    match = re.match(r"q(\d)\s*(\d{4})?", date_str, re.IGNORECASE)
    if match:
        quarter, year = match.groups()
        year = int(year) if year else reference_year
        quarter_month_map = {1: 3, 2: 6, 3: 9, 4: 12}
        month = quarter_month_map.get(int(quarter))
        if month:
            # Use last day of quarter month
            if month == 12:
                day = 31
            else:
                # Get last day of month
                next_month = datetime(year, month + 1, 1, tzinfo=timezone.utc)
                last_day = (next_month - timedelta(days=1)).day
                day = last_day
            try:
                return datetime(year, month, day, tzinfo=timezone.utc)
            except ValueError:
                return None

    return None


def extract_catalysts_from_text(
    text: str,
    ticker: str,
    source_signal_id: Optional[int] = None,
) -> list[dict]:
    """
    Extract catalysts from signal text using regex patterns.

    Args:
        text: Signal title + snippet
        ticker: Stock ticker (for context)
        source_signal_id: ID of source Signal (for audit trail)

    Returns:
        List of catalyst dicts with keys:
        - catalyst_type: str
        - catalyst_date: Optional[datetime]
        - description: str
        - confidence: float (0-1)
    """
    if not text:
        return []

    text_lower = text.lower()
    found_catalysts = []

    for catalyst_type, config in CATALYST_PATTERNS.items():
        # Check if any keywords match
        if not any(kw in text_lower for kw in config["keywords"]):
            continue

        # Try each pattern
        for pattern in config["patterns"]:
            matches = re.finditer(pattern, text, re.IGNORECASE)
            for match in matches:
                # Extract date if present in groups
                catalyst_date = None
                if match.groups():
                    date_str = match.group(1)
                    if date_str:
                        catalyst_date = parse_date_string(date_str)

                # Confidence based on pattern match quality
                # Higher confidence if we found a date
                confidence = 0.7 if catalyst_date else 0.5

                found_catalysts.append({
                    "catalyst_type": catalyst_type,
                    "catalyst_date": catalyst_date,
                    "description": f"Extracted from signal: {text[:200]}...",
                    "confidence": confidence,
                })

                # Only take first match per pattern to avoid duplicates
                break

    # Deduplicate by type (keep highest confidence per type)
    deduped = {}
    for catalyst in found_catalysts:
        ctype = catalyst["catalyst_type"]
        if ctype not in deduped or catalyst["confidence"] > deduped[ctype]["confidence"]:
            deduped[ctype] = catalyst

    return list(deduped.values())


def save_catalysts(
    session: Session,
    ticker: str,
    catalysts: list[dict],
    source_signal_id: Optional[int] = None,
) -> list[Catalyst]:
    """
    Save extracted catalysts to database.

    Args:
        session: Database session
        ticker: Stock ticker
        catalysts: List of catalyst dicts from extract_catalysts_from_text()
        source_signal_id: ID of source Signal

    Returns:
        List of saved Catalyst objects
    """
    saved = []
    for cat in catalysts:
        # Check if this catalyst already exists (by ticker, type, date)
        existing = (
            session.query(Catalyst)
            .filter(Catalyst.ticker == ticker)
            .filter(Catalyst.catalyst_type == cat["catalyst_type"])
            .filter(Catalyst.catalyst_date == cat.get("catalyst_date"))
            .first()
        )

        if existing:
            # Update confidence if new one is higher
            if cat["confidence"] > existing.confidence:
                existing.confidence = cat["confidence"]
                session.commit()
                saved.append(existing)
            continue

        # Create new catalyst
        catalyst = Catalyst(
            ticker=ticker,
            catalyst_date=cat.get("catalyst_date"),
            catalyst_type=cat["catalyst_type"],
            description=cat["description"],
            source_signal_id=source_signal_id,
            confidence=cat["confidence"],
        )
        session.add(catalyst)
        saved.append(catalyst)

    session.commit()

    return saved


def extract_catalysts_for_ticker(session: Session, ticker: str, signal_id: Optional[int] = None) -> int:
    """
    Extract and save catalysts from all signals for a ticker.

    Args:
        session: Database session
        ticker: Stock ticker
        signal_id: If provided, only process this signal; else process all recent signals

    Returns:
        Number of catalysts extracted
    """
    if signal_id:
        signals = session.query(Signal).filter(Signal.id == signal_id).all()
    else:
        # Get recent signals (last 30 days)
        cutoff = datetime.now(timezone.utc) - timedelta(days=30)
        signals = (
            session.query(Signal)
            .filter(Signal.ticker == ticker)
            .filter(Signal.published_at >= cutoff)
            .all()
        )

    total_extracted = 0
    for signal in signals:
        text = (signal.title or "") + " " + (signal.text_snippet or "")
        catalysts = extract_catalysts_from_text(text, ticker, source_signal_id=signal.id)
        if catalysts:
            save_catalysts(session, ticker, catalysts, source_signal_id=signal.id)
            total_extracted += len(catalysts)

    return total_extracted
