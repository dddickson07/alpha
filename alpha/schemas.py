"""Pydantic schemas for API request/response validation."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class SignalCreate(BaseModel):
    """Schema for creating a new signal."""

    ticker: str = Field(..., min_length=1, max_length=10, description="Stock ticker (e.g., AAPL)")
    source: str = Field(..., min_length=1, max_length=100, description="Source identifier")
    title: str = Field(..., min_length=1, max_length=500, description="Headline/title")
    text_snippet: Optional[str] = Field(None, max_length=2048, description="First 500 chars")
    url: str = Field(..., max_length=2048, description="Canonical source URL")
    sentiment_score: Optional[float] = Field(None, ge=-1, le=1, description="Sentiment -1 to +1")
    published_at: datetime = Field(..., description="When source published")


class SignalResponse(SignalCreate):
    """Schema for returning signal data."""

    id: int
    created_at: datetime = Field(..., description="When ingested into Alpha")
    dedup_hash: Optional[str] = None

    class Config:
        from_attributes = True


class BackfillRequest(BaseModel):
    """Schema for backfill CLI/API request."""

    ticker: str = Field(..., min_length=1, max_length=10, description="Ticker to backfill")
    days: int = Field(30, ge=1, le=365, description="Number of days to fetch")
    sources: Optional[list[str]] = Field(
        None, description="Specific sources to use (e.g., ['rss:sec', 'reddit'])"
    )


class BackfillResponse(BaseModel):
    """Schema for backfill response."""

    ticker: str
    sources_requested: list[str]
    signals_fetched: int
    signals_stored: int
    signals_deduped: int
    elapsed_seconds: float


class StockScoreResponse(BaseModel):
    """Schema for stock score response."""

    ticker: str
    composite_score: float
    sentiment_trend: Optional[float] = None
    recency_weight: Optional[float] = None
    mention_volume: Optional[float] = None
    signal_count: Optional[int] = None
    score_date: datetime

    class Config:
        from_attributes = True


class CatalystResponse(BaseModel):
    """Schema for catalyst response."""

    id: int
    ticker: str
    catalyst_type: str
    catalyst_date: Optional[datetime] = None
    description: str
    confidence: float
    extracted_at: datetime

    class Config:
        from_attributes = True


class AlertResponse(BaseModel):
    """Schema for alert response."""

    id: int
    ticker: str
    message: str
    score_change: float
    previous_score: Optional[float] = None
    new_score: Optional[float] = None
    seen: int  # 0 = unseen, 1 = seen
    created_at: datetime

    class Config:
        from_attributes = True


class JobLogResponse(BaseModel):
    """Schema for job log response."""

    id: int
    job_type: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    status: str
    error_message: Optional[str] = None
    tickers_processed: Optional[int] = None

    class Config:
        from_attributes = True
