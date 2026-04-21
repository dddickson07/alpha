"""Main signal ingestion pipeline."""

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from alpha.dedup import deduplicate_signal, log_dedup, compute_fuzzy_hash
from alpha.models import Signal
from alpha.sources import RSSSource, RedditSource

logger = logging.getLogger(__name__)


class SignalIngestionPipeline:
    """Orchestrates fetching, deduping, and storing signals."""

    def __init__(self, session: Session):
        """Initialize pipeline with database session."""
        self.session = session
        self.rss_source = RSSSource()
        self.reddit_source = RedditSource()

    async def ingest_ticker(
        self,
        ticker: str,
        days: int = 30,
        sources: list[str] | None = None,
    ) -> dict:
        """
        Ingest signals for a ticker from all configured sources.

        Args:
            ticker: Stock ticker (e.g., "AAPL")
            days: Number of days to backfill
            sources: Optional list of sources to use (e.g., ["rss", "reddit"])

        Returns:
            Dict with ingestion stats: {
                "ticker": str,
                "signals_fetched": int,
                "signals_stored": int,
                "signals_deduped": int,
                "sources": list[str],
            }
        """
        if sources is None:
            sources = ["rss", "reddit"]

        stats = {
            "ticker": ticker,
            "signals_fetched": 0,
            "signals_stored": 0,
            "signals_deduped": 0,
            "sources": sources,
        }

        # Fetch from each source
        all_raw_signals = []
        if "rss" in sources:
            rss_signals = await self.rss_source.fetch_signals(ticker, days)
            all_raw_signals.extend(
                [(sig, "rss:sec_filings") for sig in rss_signals]
            )
            logger.info(f"Fetched {len(rss_signals)} signals from RSS for {ticker}")

        if "reddit" in sources:
            reddit_signals = await self.reddit_source.fetch_signals(ticker, days)
            all_raw_signals.extend(
                [(sig, "reddit") for sig in reddit_signals]
            )
            logger.info(f"Fetched {len(reddit_signals)} signals from Reddit for {ticker}")

        stats["signals_fetched"] = len(all_raw_signals)

        # Dedupe and store
        for raw_signal, source in all_raw_signals:
            # Check for duplicates
            is_dup, dup_id = deduplicate_signal(
                self.session,
                ticker,
                raw_signal["url"],
                raw_signal["title"] + " " + (raw_signal.get("text_snippet") or ""),
            )

            if is_dup:
                log_dedup(self.session, ticker, raw_signal["url"], source, "url_or_fuzzy", dup_id)
                stats["signals_deduped"] += 1
                logger.debug(f"Skipped duplicate: {raw_signal['title'][:50]}...")
                continue

            # Compute dedup hash
            dedup_hash = compute_fuzzy_hash(
                raw_signal["title"] + " " + (raw_signal.get("text_snippet") or "")
            )

            # Create and store signal
            signal = Signal(
                ticker=ticker,
                source=source,
                title=raw_signal["title"],
                text_snippet=raw_signal.get("text_snippet"),
                url=raw_signal["url"],
                sentiment_score=raw_signal.get("sentiment_score", 0.0),
                published_at=raw_signal["published_at"],
                dedup_hash=dedup_hash,
            )
            self.session.add(signal)
            stats["signals_stored"] += 1
            logger.debug(
                f"Stored signal: {ticker} | {source} | {raw_signal['title'][:50]}..."
            )

        # Commit all changes
        self.session.commit()
        logger.info(
            f"Ingestion complete for {ticker}: "
            f"{stats['signals_stored']} stored, {stats['signals_deduped']} deduped"
        )

        return stats


async def ingest_ticker_async(
    session: Session,
    ticker: str,
    days: int = 30,
    sources: list[str] | None = None,
) -> dict:
    """Async wrapper for ingesting a single ticker."""
    pipeline = SignalIngestionPipeline(session)
    return await pipeline.ingest_ticker(ticker, days, sources)


def ingest_ticker_sync(
    session: Session,
    ticker: str,
    days: int = 30,
    sources: list[str] | None = None,
) -> dict:
    """Synchronous wrapper for ingesting a single ticker."""
    return asyncio.run(ingest_ticker_async(session, ticker, days, sources))
