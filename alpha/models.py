"""SQLAlchemy ORM models for Signal persistence."""

from datetime import datetime
from typing import Optional

from sqlalchemy import Column, DateTime, Float, Index, Integer, String, Text, Unicode, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.sql import func

from alpha.config import config


class Base(DeclarativeBase):
    """Base class for all ORM models."""

    pass


class Signal(Base):
    """A single stock signal from any source."""

    __tablename__ = "signals"

    id = Column(Integer, primary_key=True)
    ticker = Column(Unicode(10), nullable=False)
    source = Column(Unicode(100), nullable=False)  # e.g. "rss:sec_filings", "reddit:wsb"
    title = Column(Unicode(500), nullable=False)
    text_snippet = Column(Text, nullable=True)  # first 500 chars of body
    url = Column(Unicode(2048), nullable=False, unique=False)
    sentiment_score = Column(Float, nullable=True)  # -1 to +1
    published_at = Column(DateTime, nullable=False)  # when source published it
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    dedup_hash = Column(Unicode(64), nullable=True)  # SHA256 for fuzzy dedup

    __table_args__ = (
        Index("ix_signals_ticker", "ticker"),
        Index("ix_signals_ticker_source", "ticker", "source"),
        Index("ix_signals_url_ticker", "url", "ticker"),
        Index("ix_signals_dedup_hash", "dedup_hash"),
        Index("ix_signals_published_at", "published_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<Signal(ticker={self.ticker}, source={self.source}, "
            f"url={self.url[:50]}..., sentiment={self.sentiment_score})>"
        )


class DedupLog(Base):
    """Track deduplication attempts for audit."""

    __tablename__ = "dedup_logs"

    id = Column(Integer, primary_key=True)
    ticker = Column(Unicode(10), nullable=False)
    source = Column(Unicode(100), nullable=False)
    url = Column(Unicode(2048), nullable=False)
    dedup_method = Column(Unicode(50), nullable=False)  # "exact_url", "fuzzy_text"
    duplicate_of_id = Column(Integer, nullable=True)  # Signal.id if deduped
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    def __repr__(self) -> str:
        return (
            f"<DedupLog(ticker={self.ticker}, method={self.dedup_method}, "
            f"duplicate_of={self.duplicate_of_id})>"
        )


class StockScore(Base):
    """Composite daily score for a stock ticker."""

    __tablename__ = "stock_scores"

    id = Column(Integer, primary_key=True)
    ticker = Column(Unicode(10), nullable=False, index=True)
    score_date = Column(DateTime, nullable=False, index=True)  # Date this score was computed
    composite_score = Column(Float, nullable=False)  # Final weighted score
    sentiment_trend = Column(Float, nullable=True)  # Slope of sentiment over last N signals
    recency_weight = Column(Float, nullable=True)  # Exponential decay contribution
    mention_volume = Column(Float, nullable=True)  # Count of signals in window
    signal_count = Column(Integer, nullable=True)  # How many signals contributed
    computed_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_stock_scores_ticker_date", "ticker", "score_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<StockScore(ticker={self.ticker}, date={self.score_date}, "
            f"score={self.composite_score:.3f})>"
        )


class Catalyst(Base):
    """Upcoming or recent catalyst event for a stock."""

    __tablename__ = "catalysts"

    id = Column(Integer, primary_key=True)
    ticker = Column(Unicode(10), nullable=False, index=True)
    catalyst_date = Column(DateTime, nullable=True, index=True)  # When event occurs (may be None if TBD)
    catalyst_type = Column(Unicode(100), nullable=False)  # e.g. "earnings", "fda_decision", "merger_close"
    description = Column(Text, nullable=False)  # Human-readable summary
    source_signal_id = Column(Integer, nullable=True)  # FK to Signal (may be None if manual)
    confidence = Column(Float, nullable=False, default=0.5)  # 0.0-1.0 confidence in extraction
    extracted_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_catalysts_ticker_date", "ticker", "catalyst_date"),
    )

    def __repr__(self) -> str:
        return (
            f"<Catalyst(ticker={self.ticker}, type={self.catalyst_type}, "
            f"date={self.catalyst_date}, confidence={self.confidence:.2f})>"
        )


class Alert(Base):
    """In-app notification for significant score changes."""

    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True)
    ticker = Column(Unicode(10), nullable=False)  # Indexed via __table_args__
    message = Column(Text, nullable=False)  # Alert message for user
    score_change = Column(Float, nullable=False)  # Change in composite score
    previous_score = Column(Float, nullable=True)  # Previous score
    new_score = Column(Float, nullable=True)  # New score
    seen = Column(Integer, default=0, nullable=False)  # 0 = unseen, 1 = seen
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_alerts_ticker", "ticker"),
        Index("ix_alerts_seen", "seen"),
        Index("ix_alerts_created_at", "created_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<Alert(ticker={self.ticker}, score_change={self.score_change:.3f}, "
            f"seen={self.seen}, created_at={self.created_at})>"
        )


class JobLog(Base):
    """Log entry for scheduled jobs."""

    __tablename__ = "job_logs"

    id = Column(Integer, primary_key=True)
    job_type = Column(Unicode(100), nullable=False)  # e.g., "daily_refresh"
    started_at = Column(DateTime, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    status = Column(Unicode(20), nullable=False)  # "running", "success", "failed"
    error_message = Column(Text, nullable=True)
    tickers_processed = Column(Integer, nullable=True)  # Count of tickers processed

    __table_args__ = (
        Index("ix_job_logs_job_type", "job_type"),
        Index("ix_job_logs_status", "status"),
        Index("ix_job_logs_started_at", "started_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<JobLog(job_type={self.job_type}, status={self.status}, "
            f"started_at={self.started_at}, finished_at={self.finished_at})>"
        )


# Database engine and session factory
engine = create_engine(
    config.DATABASE_URL,
    echo=False,
    pool_pre_ping=True,  # Test connections before using
)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session() -> Session:
    """Get a new database session."""
    return SessionLocal()


def init_db() -> None:
    """Create all tables."""
    Base.metadata.create_all(engine)


def drop_all() -> None:
    """Drop all tables (development only)."""
    Base.metadata.drop_all(engine)
