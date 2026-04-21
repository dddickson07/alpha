#!/usr/bin/env python3
"""Seed test data into the database."""

from datetime import datetime, timedelta, timezone

from alpha.models import Signal, get_session, init_db

# Sample signals for testing
TEST_SIGNALS = [
    {
        "ticker": "AAPL",
        "source": "rss:sec_filings",
        "title": "Apple Inc. Files 8-K",
        "text_snippet": "Apple Inc. has filed an 8-K with material news",
        "url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000320193&type=8-K&dateb=&owner=exclude&count=100",
        "sentiment_score": 0.2,
        "published_at": datetime.now(timezone.utc) - timedelta(days=1),
    },
    {
        "ticker": "AAPL",
        "source": "rss:sec_filings",
        "title": "Apple Beats Earnings Expectations",
        "text_snippet": "Apple reported better-than-expected Q3 earnings",
        "url": "https://example.com/aapl-earnings-beat",
        "sentiment_score": 0.8,
        "published_at": datetime.now(timezone.utc) - timedelta(days=2),
    },
    {
        "ticker": "TSLA",
        "source": "rss:sec_filings",
        "title": "Tesla Files SEC Documents",
        "text_snippet": "Tesla Inc. has filed quarterly reports with SEC",
        "url": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001318605&type=&dateb=&owner=exclude&count=100",
        "sentiment_score": 0.1,
        "published_at": datetime.now(timezone.utc) - timedelta(days=3),
    },
    {
        "ticker": "TSLA",
        "source": "rss:sec_filings",
        "title": "Tesla Stock Crashes After Miss",
        "text_snippet": "Tesla stock fell 15% after missing earnings forecasts",
        "url": "https://example.com/tsla-earnings-miss",
        "sentiment_score": -0.7,
        "published_at": datetime.now(timezone.utc) - timedelta(days=4),
    },
    {
        "ticker": "NVDA",
        "source": "rss:sec_filings",
        "title": "NVIDIA Achieves Record Revenue",
        "text_snippet": "NVIDIA reports record quarterly revenue driven by AI demand",
        "url": "https://example.com/nvda-record-revenue",
        "sentiment_score": 0.9,
        "published_at": datetime.now(timezone.utc) - timedelta(days=5),
    },
    {
        "ticker": "MSFT",
        "source": "rss:sec_filings",
        "title": "Microsoft Expands AI Partnership",
        "text_snippet": "Microsoft announces expanded partnership in artificial intelligence",
        "url": "https://example.com/msft-ai-partnership",
        "sentiment_score": 0.6,
        "published_at": datetime.now(timezone.utc) - timedelta(days=6),
    },
]


def seed_data() -> None:
    """Insert test data into database."""
    print("Initializing database...")
    init_db()

    session = get_session()
    print(f"Seeding {len(TEST_SIGNALS)} test signals...")

    for signal_data in TEST_SIGNALS:
        signal = Signal(**signal_data)
        session.add(signal)

    session.commit()
    print("✓ Test data seeded successfully")

    # Show summary
    from sqlalchemy import func

    total = session.query(func.count(Signal.id)).scalar()
    by_ticker = (
        session.query(Signal.ticker, func.count(Signal.id).label("count"))
        .group_by(Signal.ticker)
        .order_by(func.count(Signal.id).desc())
        .all()
    )

    print(f"\nDatabase Summary:")
    print(f"  Total signals: {total}")
    print(f"  By ticker:")
    for ticker, count in by_ticker:
        print(f"    {ticker}: {count}")

    session.close()


if __name__ == "__main__":
    seed_data()
