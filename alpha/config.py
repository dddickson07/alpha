"""Configuration and environment loading."""

import os
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, field_validator
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Application configuration from environment variables."""

    # Database
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL", "postgresql://alpha:alpha@localhost/alpha_db"
    )

    # Redis (optional)
    REDIS_URL: Optional[str] = os.getenv("REDIS_URL")

    # Reddit API (optional)
    REDDIT_CLIENT_ID: Optional[str] = os.getenv("REDDIT_CLIENT_ID")
    REDDIT_CLIENT_SECRET: Optional[str] = os.getenv("REDDIT_CLIENT_SECRET")
    REDDIT_USER_AGENT: str = "Alpha-SignalBot/0.1.0"

    # Data ingestion
    BACKFILL_DEFAULT_DAYS: int = 30
    RSS_TIMEOUT: int = 10  # seconds
    REDDIT_TIMEOUT: int = 10  # seconds

    # Deduplication
    FUZZY_MATCH_THRESHOLD: float = 0.95  # If > 95% similar, consider duplicate
    DEDUP_LOOKBACK_DAYS: int = 90  # Only dedupe against signals < N days old

    # Job scheduling
    SCHEDULER_TIMEZONE: str = os.getenv("SCHEDULER_TIMEZONE", "America/New_York")
    REFRESH_CRON: str = os.getenv("REFRESH_CRON", "0 6 * * *")  # 6 AM ET by default
    DAILY_REFRESH_HOUR: int = 9  # Legacy; use REFRESH_CRON instead
    DAILY_REFRESH_MINUTE: int = 0

    # Alert threshold
    ALERT_THRESHOLD: float = float(os.getenv("ALERT_THRESHOLD", "0.2"))

    # Email alerts (optional)
    ALERT_EMAIL: Optional[str] = os.getenv("ALERT_EMAIL")
    SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USERNAME: Optional[str] = os.getenv("SMTP_USERNAME")
    SMTP_PASSWORD: Optional[str] = os.getenv("SMTP_PASSWORD")
    SMTP_FROM: str = os.getenv("SMTP_FROM", "alpha-signals@noreply.local")

    # API
    API_HOST: str = os.getenv("API_HOST", "127.0.0.1")
    API_PORT: int = int(os.getenv("API_PORT", "8000"))
    API_RELOAD: bool = os.getenv("API_RELOAD", "false").lower() == "true"

    # Logging
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    @classmethod
    def validate(cls) -> None:
        """Validate required configuration."""
        if not cls.DATABASE_URL:
            raise ValueError("DATABASE_URL environment variable not set")


config = Config()


class UniverseConfig(BaseModel):
    """Pydantic model for universe configuration (loaded from YAML)."""

    class MarketCapConfig(BaseModel):
        min_usd_millions: float
        max_usd_millions: Optional[float] = None
        description: Optional[str] = None

    class LiquidityConfig(BaseModel):
        min_daily_volume_shares: int
        min_daily_dollar_volume: int
        description: Optional[str] = None

    class ScoringConfig(BaseModel):
        sentiment_trend_weight: float
        recency_weight: float
        mention_volume_weight: float

    class ScoringWindowConfig(BaseModel):
        days: int
        description: Optional[str] = None

    class SentimentConfig(BaseModel):
        window_size_signals: int
        default_trend: float

    class RecencyConfig(BaseModel):
        decay_rate: float
        description: Optional[str] = None

    class MentionVolumeConfig(BaseModel):
        scale: int
        description: Optional[str] = None

    market_cap: MarketCapConfig
    liquidity: LiquidityConfig
    exchanges: list[str]
    focus_sectors: Optional[list[str]] = None
    tam_bias: Optional[bool] = False
    tam_threshold_usd_billions: Optional[float] = None
    sector_exclusions: Optional[list[str]] = None
    scoring: ScoringConfig
    scoring_window: ScoringWindowConfig
    sentiment: SentimentConfig
    recency: RecencyConfig
    mention_volume: MentionVolumeConfig

    @field_validator("scoring", mode="before")
    @classmethod
    def validate_scoring_weights(cls, v):
        """Ensure scoring weights sum to 1.0."""
        if v:
            total = v.get("sentiment_trend_weight", 0) + v.get("recency_weight", 0) + v.get("mention_volume_weight", 0)
            if abs(total - 1.0) > 0.001:  # Allow small floating point error
                raise ValueError(f"Scoring weights must sum to 1.0, got {total}")
        return v


def load_universe_config(config_path: Optional[str] = None) -> UniverseConfig:
    """
    Load universe configuration from YAML file.

    Args:
        config_path: Path to universe.yaml. If None, uses config/universe.yaml relative to project root.

    Returns:
        Validated UniverseConfig instance
    """
    if config_path is None:
        # Try to find config relative to this file
        default_path = Path(__file__).parent.parent / "config" / "universe.yaml"
        config_path = str(default_path)

    config_path = Path(config_path)
    if not config_path.exists():
        raise FileNotFoundError(f"Universe config not found at {config_path}")

    with open(config_path, "r") as f:
        data = yaml.safe_load(f)

    return UniverseConfig(**data)


# Load universe config at module startup
try:
    universe_config = load_universe_config()
except Exception as e:
    import logging
    logger = logging.getLogger(__name__)
    logger.warning(f"Could not load universe config: {e}; will use defaults")
    # Create a minimal default config if load fails
    universe_config = None
