"""Data source adapters for ingesting signals."""

import asyncio
import hashlib
import logging
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Optional

import aiohttp
import feedparser

from alpha.config import config
from alpha.sentiment import compute_sentiment

logger = logging.getLogger(__name__)


class BaseSource(ABC):
    """Base class for all signal sources."""

    @abstractmethod
    async def fetch_signals(self, ticker: str, days: int = 30) -> list[dict]:
        """
        Fetch signals for a ticker from the last N days.

        Args:
            ticker: Stock ticker (e.g., "AAPL")
            days: Number of days to look back

        Returns:
            List of dicts with keys: title, text_snippet, url, published_at, sentiment_score
        """
        pass

    def _compute_dedup_hash(self, ticker: str, url: str, text: str) -> str:
        """Compute SHA256 hash for deduplication."""
        # Normalize text: lowercase, remove URLs and dates
        normalized_text = text.lower()
        combined = f"{ticker}:{url}:{normalized_text}"
        return hashlib.sha256(combined.encode()).hexdigest()


class RSSSource(BaseSource):
    """Ingest signals from RSS feeds (SEC filings, financial news)."""

    FEEDS = {
        "sec_filings": "https://www.sec.gov/rss/latest.xml",  # All filings
        "sec_8k": "https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&type=8-K&dateb=&owner=exclude&count=100&rss=1",
    }

    async def fetch_signals(self, ticker: str, days: int = 30) -> list[dict]:
        """Fetch signals from SEC RSS feed."""
        signals = []
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

        for feed_name, feed_url in self.FEEDS.items():
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(feed_url, timeout=config.RSS_TIMEOUT) as resp:
                        if resp.status != 200:
                            logger.warning(f"RSS feed {feed_name} returned {resp.status}")
                            continue

                        content = await resp.text()
                        feed = feedparser.parse(content)

                        for entry in feed.entries:
                            # Check if ticker mentioned in entry
                            entry_text = (entry.get("title", "") + " " + entry.get("summary", "")).upper()
                            if ticker.upper() not in entry_text:
                                continue

                            # Parse published date
                            try:
                                pub_date_tuple = entry.get("published_parsed")
                                if pub_date_tuple:
                                    pub_date = datetime(*pub_date_tuple[:6], tzinfo=timezone.utc)
                                else:
                                    pub_date = datetime.now(timezone.utc)
                            except (TypeError, ValueError):
                                pub_date = datetime.now(timezone.utc)

                            # Skip if outside date range
                            if pub_date < cutoff_date:
                                continue

                            title = entry.get("title", "")[:500]
                            text = entry.get("summary", "")[:2048]
                            url = entry.get("link", "")
                            sentiment = compute_sentiment(title + " " + text)

                            if url:  # Only store if URL present
                                signals.append(
                                    {
                                        "source": f"rss:{feed_name}",
                                        "title": title,
                                        "text_snippet": text,
                                        "url": url,
                                        "published_at": pub_date,
                                        "sentiment_score": sentiment,
                                    }
                                )

            except asyncio.TimeoutError:
                logger.error(f"Timeout fetching RSS feed {feed_name}")
            except Exception as e:
                logger.error(f"Error fetching RSS feed {feed_name}: {e}")

        return signals


class RedditSource(BaseSource):
    """Ingest signals from Reddit (if API credentials provided)."""

    def __init__(self):
        """Initialize Reddit API client if credentials available."""
        self.enabled = bool(config.REDDIT_CLIENT_ID and config.REDDIT_CLIENT_SECRET)
        if self.enabled:
            try:
                import praw

                self.reddit = praw.Reddit(
                    client_id=config.REDDIT_CLIENT_ID,
                    client_secret=config.REDDIT_CLIENT_SECRET,
                    user_agent=config.REDDIT_USER_AGENT,
                )
            except Exception as e:
                logger.error(f"Failed to initialize Reddit API: {e}")
                self.enabled = False

    async def fetch_signals(self, ticker: str, days: int = 30) -> list[dict]:
        """Fetch signals from Reddit subreddits."""
        if not self.enabled:
            logger.info("Reddit API not configured; skipping")
            return []

        signals = []
        cutoff_timestamp = (datetime.now(timezone.utc) - timedelta(days=days)).timestamp()
        subreddits = ["investing", "stocks", "wallstreetbets"]

        try:
            for subreddit_name in subreddits:
                subreddit = self.reddit.subreddit(subreddit_name)

                # Search for ticker in recent posts
                for post in subreddit.search(ticker, time_filter="month", limit=50):
                    if post.created_utc < cutoff_timestamp:
                        continue

                    pub_date = datetime.fromtimestamp(post.created_utc, tz=timezone.utc)
                    title = post.title[:500]
                    text = post.selftext[:2048]
                    url = post.url

                    # Skip if URL is internal Reddit URL (self-posts)
                    if "reddit.com" in url and "/r/" in url:
                        url = f"https://reddit.com{post.permalink}"

                    sentiment = compute_sentiment(title + " " + text)

                    signals.append(
                        {
                            "source": f"reddit:{subreddit_name}",
                            "title": title,
                            "text_snippet": text,
                            "url": url,
                            "published_at": pub_date,
                            "sentiment_score": sentiment,
                        }
                    )

        except Exception as e:
            logger.error(f"Error fetching Reddit signals: {e}")

        return signals
