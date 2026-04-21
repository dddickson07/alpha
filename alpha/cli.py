"""Command-line interface for Alpha signal aggregator."""

import asyncio
import logging
import sys
import time
from typing import Optional

import click

from alpha.config import config
from alpha.ingest import ingest_ticker_sync
from alpha.models import Signal, get_session, init_db, drop_all, StockScore, Catalyst, Alert
from alpha.scoring import compute_composite_score, save_stock_score, get_top_scores
from alpha.catalysts import extract_catalysts_for_ticker
from alpha.export import export_signals_csv, export_scores_csv
from alpha.alerts import get_unseen_alerts, mark_alert_seen

# Configure logging
logging.basicConfig(
    level=config.LOG_LEVEL,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@click.group()
def main():
    """Alpha: Small-cap stock signal aggregator (research aid, not financial advice)."""
    pass


@main.command()
def init():
    """Initialize database schema."""
    try:
        click.echo("Initializing database...")
        init_db()
        click.echo(click.style("✓ Database initialized", fg="green"))
    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        sys.exit(1)


@main.command()
@click.option("--force", is_flag=True, help="Force drop without confirmation")
def reset(force: bool):
    """Drop all tables (development only)."""
    if not force:
        if not click.confirm("Drop all tables? This cannot be undone."):
            click.echo("Cancelled")
            return

    try:
        drop_all()
        click.echo(click.style("✓ All tables dropped", fg="green"))
    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        sys.exit(1)


@main.command()
@click.option("--ticker", required=True, help="Stock ticker (e.g., AAPL)")
@click.option("--days", default=30, type=int, help="Days to backfill (default 30)")
@click.option(
    "--sources",
    multiple=True,
    help="Data sources to use (rss, reddit). Defaults to all.",
)
def backfill(ticker: str, days: int, sources: tuple[str, ...]):
    """
    Backfill signals for a ticker.

    Example:
        alpha backfill --ticker AAPL --days 30
        alpha backfill --ticker TSLA --days 7 --sources rss
    """
    ticker = ticker.upper()

    if days < 1 or days > 365:
        click.echo(click.style("✗ Days must be between 1 and 365", fg="red"), err=True)
        sys.exit(1)

    source_list = list(sources) if sources else ["rss", "reddit"]

    click.echo(f"Backfilling {ticker} for last {days} days...")
    click.echo(f"Sources: {', '.join(source_list)}")

    start_time = time.time()
    try:
        session = get_session()
        stats = ingest_ticker_sync(session, ticker, days, source_list)

        elapsed = time.time() - start_time
        click.echo("")
        click.echo(click.style("✓ Backfill complete", fg="green"))
        click.echo(f"  Signals fetched:   {stats['signals_fetched']}")
        click.echo(f"  Signals stored:    {stats['signals_stored']}")
        click.echo(f"  Signals deduped:   {stats['signals_deduped']}")
        click.echo(f"  Elapsed time:      {elapsed:.2f}s")

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Backfill failed: {e}", fg="red"), err=True)
        logger.exception("Backfill error")
        sys.exit(1)


@main.command()
@click.option("--ticker", help="Filter by ticker")
@click.option("--source", help="Filter by source")
@click.option("--limit", default=20, type=int, help="Limit results")
@click.option("--json", "output_json", is_flag=True, help="Output as JSON")
def list_signals(ticker: Optional[str], source: Optional[str], limit: int, output_json: bool):
    """
    List ingested signals.

    Example:
        alpha list-signals --ticker AAPL --limit 10
        alpha list-signals --source "rss:sec_filings"
    """
    try:
        session = get_session()
        query = session.query(Signal)

        if ticker:
            query = query.filter(Signal.ticker == ticker.upper())

        if source:
            query = query.filter(Signal.source == source)

        signals = (
            query.order_by(Signal.published_at.desc())
            .limit(limit)
            .all()
        )

        if output_json:
            import json
            from datetime import datetime

            def json_serializer(obj):
                if isinstance(obj, datetime):
                    return obj.isoformat()
                raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

            data = [
                {
                    "id": s.id,
                    "ticker": s.ticker,
                    "source": s.source,
                    "title": s.title,
                    "sentiment": s.sentiment_score,
                    "published_at": s.published_at,
                    "url": s.url,
                }
                for s in signals
            ]
            click.echo(json.dumps(data, indent=2, default=json_serializer))
        else:
            if not signals:
                click.echo("No signals found")
                return

            click.echo(f"Found {len(signals)} signal(s)\n")
            for sig in signals:
                sentiment_emoji = "📈" if (sig.sentiment_score or 0) > 0 else "📉" if (sig.sentiment_score or 0) < 0 else "➡️"
                click.echo(f"{sentiment_emoji} [{sig.ticker}] {sig.source}")
                click.echo(f"   {sig.title[:70]}")
                click.echo(f"   Sentiment: {sig.sentiment_score:.2f} | {sig.published_at.strftime('%Y-%m-%d %H:%M')}")
                click.echo(f"   {sig.url[:80]}")
                click.echo()

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        logger.exception("List signals error")
        sys.exit(1)


@main.command()
def stats():
    """
    Show overall statistics.

    Example:
        alpha stats
    """
    try:
        from sqlalchemy import func

        session = get_session()

        total = session.query(func.count(Signal.id)).scalar()
        unique_tickers = session.query(func.count(func.distinct(Signal.ticker))).scalar()
        unique_sources = session.query(func.count(func.distinct(Signal.source))).scalar()

        by_ticker = (
            session.query(Signal.ticker, func.count(Signal.id).label("count"))
            .group_by(Signal.ticker)
            .order_by(func.count(Signal.id).desc())
            .all()
        )

        click.echo("Alpha Statistics")
        click.echo("=" * 50)
        click.echo(f"Total signals:      {total}")
        click.echo(f"Unique tickers:     {unique_tickers}")
        click.echo(f"Unique sources:     {unique_sources}")

        if by_ticker:
            click.echo("\nSignals by Ticker:")
            for ticker, count in by_ticker:
                click.echo(f"  {ticker:8} {count:4} signals")

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        logger.exception("Stats error")
        sys.exit(1)


@main.command()
@click.option("--host", default=config.API_HOST, help="API host")
@click.option("--port", default=config.API_PORT, type=int, help="API port")
@click.option("--reload", is_flag=True, help="Enable auto-reload")
def serve(host: str, port: int, reload: bool):
    """
    Start the FastAPI development server.

    Example:
        alpha serve
        alpha serve --host 0.0.0.0 --port 8001 --reload
    """
    import uvicorn

    click.echo(f"Starting API server on {host}:{port}")
    click.echo("Visit http://localhost:8000/docs for interactive API docs")

    try:
        from alpha.api import app

        uvicorn.run(app, host=host, port=port, reload=reload)
    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        sys.exit(1)


@main.command()
@click.option("--ticker", required=True, help="Stock ticker (e.g., AAPL)")
@click.option("--json", "output_json", is_flag=True, help="Output as JSON")
def score(ticker: str, output_json: bool):
    """
    Compute and display composite score for a ticker.

    The score combines:
    - sentiment_trend: Slope of sentiment over recent signals
    - recency_weight: Age-weighted signal importance
    - mention_volume: Signal count in rolling window

    Weights are tunable via config/universe.yaml

    Example:
        alpha score --ticker AAPL
        alpha score --ticker TSLA --json
    """
    ticker = ticker.upper()

    try:
        session = get_session()

        # Compute score
        score_dict = compute_composite_score(session, ticker)

        # Save to database
        saved_score = save_stock_score(session, ticker, **score_dict)

        if output_json:
            import json
            from datetime import datetime

            def json_serializer(obj):
                if isinstance(obj, datetime):
                    return obj.isoformat()
                raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

            data = {
                "ticker": ticker,
                "composite_score": saved_score.composite_score,
                "sentiment_trend": saved_score.sentiment_trend,
                "recency_weight": saved_score.recency_weight,
                "mention_volume": saved_score.mention_volume,
                "signal_count": saved_score.signal_count,
                "score_date": saved_score.score_date,
            }
            click.echo(json.dumps(data, indent=2, default=json_serializer))
        else:
            click.echo(f"\nScore for {ticker}")
            click.echo("=" * 50)
            click.echo(f"Composite Score:    {saved_score.composite_score:>8.4f}")
            click.echo(f"Sentiment Trend:    {saved_score.sentiment_trend:>8.4f}")
            click.echo(f"Recency Weight:     {saved_score.recency_weight:>8.4f}")
            click.echo(f"Mention Volume:     {saved_score.mention_volume:>8.4f}")
            click.echo(f"Signal Count:       {saved_score.signal_count:>8}")
            click.echo(f"Computed At:        {saved_score.score_date}")

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        logger.exception("Score computation error")
        sys.exit(1)


@main.command()
@click.option("--limit", default=20, type=int, help="Number of top scores to show")
@click.option("--json", "output_json", is_flag=True, help="Output as JSON")
def top_scores(limit: int, output_json: bool):
    """
    Show top-ranked tickers by recent composite score.

    Useful for identifying stocks with strongest signal confluence.

    Example:
        alpha top-scores --limit 10
        alpha top-scores --limit 50 --json
    """
    try:
        session = get_session()
        scores = get_top_scores(session, limit=limit)

        if not scores:
            click.echo("No scores found. Run 'alpha score --ticker AAPL' to compute scores.")
            session.close()
            return

        if output_json:
            import json
            data = [{"ticker": ticker, "score": float(score)} for ticker, score in scores]
            click.echo(json.dumps(data, indent=2))
        else:
            click.echo(f"\nTop {len(scores)} Scores")
            click.echo("=" * 50)
            click.echo(f"{'Rank':<6} {'Ticker':<10} {'Score':<10}")
            click.echo("-" * 50)
            for rank, (ticker, score) in enumerate(scores, 1):
                click.echo(f"{rank:<6} {ticker:<10} {score:>8.4f}")

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        logger.exception("Top scores error")
        sys.exit(1)


@main.command()
@click.option("--ticker", required=True, help="Stock ticker (e.g., AAPL)")
@click.option("--json", "output_json", is_flag=True, help="Output as JSON")
def extract_catalysts(ticker: str, output_json: bool):
    """
    Extract and display catalysts for a ticker.

    Catalysts are key events (earnings, FDA decisions, mergers, etc.)
    extracted from recent signals using regex pattern matching.

    Example:
        alpha extract-catalysts --ticker AAPL
        alpha extract-catalysts --ticker TSLA --json
    """
    ticker = ticker.upper()

    try:
        session = get_session()

        # Extract catalysts from recent signals
        count = extract_catalysts_for_ticker(session, ticker)

        # Fetch extracted catalysts
        catalysts = (
            session.query(Catalyst)
            .filter(Catalyst.ticker == ticker)
            .order_by(Catalyst.catalyst_date.desc().nulls_last())
            .all()
        )

        if output_json:
            import json
            from datetime import datetime

            def json_serializer(obj):
                if isinstance(obj, datetime):
                    return obj.isoformat()
                raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

            data = [
                {
                    "id": c.id,
                    "ticker": c.ticker,
                    "catalyst_type": c.catalyst_type,
                    "catalyst_date": c.catalyst_date,
                    "description": c.description,
                    "confidence": c.confidence,
                }
                for c in catalysts
            ]
            click.echo(json.dumps(data, indent=2, default=json_serializer))
        else:
            click.echo(f"\nCatalysts for {ticker}")
            click.echo("=" * 80)

            if not catalysts:
                click.echo("No catalysts found.")
            else:
                click.echo(f"Found {len(catalysts)} catalyst(s)\n")
                for cat in catalysts:
                    confidence_pct = int(cat.confidence * 100)
                    date_str = cat.catalyst_date.strftime("%Y-%m-%d") if cat.catalyst_date else "TBD"
                    click.echo(f"[{cat.catalyst_type.upper()}] {date_str} (confidence: {confidence_pct}%)")
                    click.echo(f"  {cat.description[:70]}...")
                    click.echo()

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        logger.exception("Catalyst extraction error")
        sys.exit(1)


@main.command()
@click.option("--ticker", help="Filter by ticker")
@click.option("--days", default=30, type=int, help="Days of lookback (default 30)")
@click.option("--format", type=click.Choice(["csv", "json"]), default="csv", help="Output format")
@click.option("--output", "-o", help="Output file (default: stdout)")
def export(ticker: Optional[str], days: int, format: str, output: Optional[str]):
    """
    Export signals to CSV or JSON format.

    Example:
        alpha export --ticker AAPL --days 30 --format csv -o signals.csv
        alpha export --format csv > all_signals.csv
    """
    try:
        session = get_session()

        if format == "csv":
            import io

            output_buffer = io.BytesIO()
            count = export_signals_csv(session, output_buffer, ticker=ticker, days=days)

            csv_content = output_buffer.getvalue().decode("utf-8")

            if output:
                with open(output, "w") as f:
                    f.write(csv_content)
                click.echo(
                    click.style(f"✓ Exported {count} signal(s) to {output}", fg="green")
                )
            else:
                click.echo(csv_content, nl=False)

        else:  # json
            import json
            from datetime import datetime

            def json_serializer(obj):
                if isinstance(obj, datetime):
                    return obj.isoformat()
                raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

            from datetime import datetime, timedelta, timezone

            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
            query = session.query(Signal).filter(Signal.published_at >= cutoff_date)

            if ticker:
                query = query.filter(Signal.ticker == ticker.upper())

            signals = query.order_by(Signal.published_at.desc()).all()

            data = [
                {
                    "id": s.id,
                    "ticker": s.ticker,
                    "source": s.source,
                    "title": s.title,
                    "sentiment": s.sentiment_score,
                    "published_at": s.published_at,
                    "url": s.url,
                }
                for s in signals
            ]

            json_content = json.dumps(data, indent=2, default=json_serializer)

            if output:
                with open(output, "w") as f:
                    f.write(json_content)
                click.echo(
                    click.style(f"✓ Exported {len(signals)} signal(s) to {output}", fg="green")
                )
            else:
                click.echo(json_content)

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Export failed: {e}", fg="red"), err=True)
        logger.exception("Export error")
        sys.exit(1)


@main.command()
@click.option("--ticker", help="Filter by ticker")
@click.option("--seen", type=bool, help="Filter by seen status")
@click.option("--limit", default=20, type=int, help="Limit results")
@click.option("--json", "output_json", is_flag=True, help="Output as JSON")
def alerts(ticker: Optional[str], seen: Optional[bool], limit: int, output_json: bool):
    """
    List in-app alerts for score changes.

    Example:
        alpha alerts
        alpha alerts --ticker AAPL
        alpha alerts --ticker AAPL --json
    """
    try:
        session = get_session()

        query = session.query(Alert)

        if ticker:
            query = query.filter(Alert.ticker == ticker.upper())

        if seen is not None:
            query = query.filter(Alert.seen == (1 if seen else 0))

        alert_list = (
            query.order_by(Alert.created_at.desc())
            .limit(limit)
            .all()
        )

        if output_json:
            import json
            from datetime import datetime

            def json_serializer(obj):
                if isinstance(obj, datetime):
                    return obj.isoformat()
                raise TypeError(f"Object of type {type(obj)} is not JSON serializable")

            data = [
                {
                    "id": a.id,
                    "ticker": a.ticker,
                    "message": a.message,
                    "score_change": a.score_change,
                    "previous_score": a.previous_score,
                    "new_score": a.new_score,
                    "seen": bool(a.seen),
                    "created_at": a.created_at,
                }
                for a in alert_list
            ]
            click.echo(json.dumps(data, indent=2, default=json_serializer))
        else:
            click.echo(f"\nAlerts (showing {len(alert_list)} of recent)")
            click.echo("=" * 100)

            if not alert_list:
                click.echo("No alerts found.")
            else:
                for alert in alert_list:
                    seen_badge = "[SEEN]" if alert.seen else "[NEW]"
                    click.echo(
                        f"{seen_badge} {alert.created_at.strftime('%Y-%m-%d %H:%M')} - {alert.ticker}"
                    )
                    click.echo(f"  {alert.message}")
                    click.echo()

        session.close()

    except Exception as e:
        click.echo(click.style(f"✗ Error: {e}", fg="red"), err=True)
        logger.exception("Alerts error")
        sys.exit(1)


if __name__ == "__main__":
    main()
