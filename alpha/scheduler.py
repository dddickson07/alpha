"""Scheduled job runner for daily refresh and alerts."""

import logging
import smtplib
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import List, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from alpha.alerts import check_and_create_alerts
from alpha.config import config, load_universe_config
from alpha.ingest import ingest_ticker_sync
from alpha.models import Alert, JobLog, StockScore, get_session
from alpha.scoring import compute_composite_score, save_stock_score

logger = logging.getLogger(__name__)


def get_watchlist_tickers(session: Session) -> list[str]:
    """
    Get list of tickers to process in daily refresh.

    Returns all tickers that have scores in the database.
    """
    from sqlalchemy import distinct

    tickers = (
        session.query(distinct(StockScore.ticker))
        .order_by(StockScore.ticker)
        .all()
    )
    return [t[0] for t in tickers]


def send_alert_email(alerts: List[Alert]) -> bool:
    """
    Send summary email for triggered alerts via SMTP.

    Only called when ALERT_EMAIL env var is set.

    Args:
        alerts: List of Alert objects to include in the email.

    Returns:
        True if email sent successfully, False otherwise.
    """
    if not config.ALERT_EMAIL:
        return False

    if not alerts:
        return False

    if not config.SMTP_USERNAME or not config.SMTP_PASSWORD:
        logger.warning("ALERT_EMAIL is set but SMTP_USERNAME/SMTP_PASSWORD are missing; skipping email")
        return False

    try:
        subject = f"Alpha Alerts: {len(alerts)} score change(s) detected"
        lines = ["Alpha Signal Aggregator — Alert Summary", "=" * 50, ""]
        lines.append("The following composite score changes exceeded the alert threshold:")
        lines.append("")

        for alert in alerts:
            direction = "increased" if alert.score_change > 0 else "decreased"
            lines.append(f"  [{alert.ticker}] Score {direction} by {alert.score_change:+.3f}")
            lines.append(f"    {alert.message}")
            lines.append("")

        lines.append("=" * 50)
        lines.append("This is a research aid only, not financial advice.")

        body = "\n".join(lines)

        msg = MIMEMultipart()
        msg["From"] = config.SMTP_FROM
        msg["To"] = config.ALERT_EMAIL
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            server.sendmail(config.SMTP_FROM, config.ALERT_EMAIL, msg.as_string())

        logger.info(f"Alert email sent to {config.ALERT_EMAIL} ({len(alerts)} alerts)")
        return True

    except Exception as e:
        logger.error(f"Failed to send alert email: {e}", exc_info=True)
        return False


def daily_refresh_job():
    """Daily job to backfill, score, and alert on all tickers."""
    session = get_session()
    job_log = JobLog(
        job_type="daily_refresh",
        started_at=datetime.now(timezone.utc),
        status="running",
    )
    session.add(job_log)
    session.commit()

    # Read threshold from environment/config
    alert_threshold = config.ALERT_THRESHOLD

    try:
        # Load universe config for score defaults
        try:
            universe_config = load_universe_config()
        except Exception as e:
            logger.warning(f"Could not load universe config: {e}; using defaults")
            universe_config = None

        tickers = get_watchlist_tickers(session)
        logger.info(f"Daily refresh starting for {len(tickers)} tickers (threshold={alert_threshold})")

        processed_count = 0
        triggered_alerts: List[Alert] = []

        for ticker in tickers:
            try:
                # Backfill recent signals
                stats = ingest_ticker_sync(session, ticker, days=1, sources=["rss", "reddit"])
                logger.debug(
                    f"{ticker}: fetched {stats['signals_fetched']}, "
                    f"stored {stats['signals_stored']}, deduped {stats['signals_deduped']}"
                )

                # Recompute score
                score_dict = compute_composite_score(session, ticker)
                saved_score = save_stock_score(session, ticker, **score_dict)

                # Check for alerts using configurable threshold
                alert = check_and_create_alerts(
                    session, ticker, saved_score.composite_score, threshold=alert_threshold
                )
                if alert is not None:
                    triggered_alerts.append(alert)

                processed_count += 1

            except Exception as e:
                logger.error(f"Error processing {ticker}: {e}", exc_info=True)
                continue

        # Mark job as complete
        job_log.status = "success"
        job_log.finished_at = datetime.now(timezone.utc)
        job_log.tickers_processed = processed_count
        session.commit()

        logger.info(
            f"Daily refresh complete. Processed {processed_count}/{len(tickers)} tickers, "
            f"{len(triggered_alerts)} alert(s) triggered"
        )

        # Send email summary if configured
        if triggered_alerts and config.ALERT_EMAIL:
            send_alert_email(triggered_alerts)

    except Exception as e:
        logger.error(f"Daily refresh job failed: {e}", exc_info=True)
        job_log.status = "failed"
        job_log.error_message = str(e)
        job_log.finished_at = datetime.now(timezone.utc)
        session.commit()
    finally:
        session.close()


def start_scheduler(cron_expression: str = "0 6 * * *"):
    """
    Start the APScheduler background scheduler.

    Args:
        cron_expression: Cron expression for job timing (default "0 6 * * *" = 6am UTC daily)
    """
    scheduler = BackgroundScheduler()

    # Parse cron expression
    # Format: minute hour day month day_of_week
    trigger = CronTrigger.from_crontab(cron_expression, timezone=config.SCHEDULER_TIMEZONE)

    scheduler.add_job(daily_refresh_job, trigger=trigger, id="daily_refresh")

    scheduler.start()
    logger.info(f"Scheduler started with cron: {cron_expression}")

    return scheduler


def get_job_logs(session: Session, job_type: str = "daily_refresh", limit: int = 20) -> list[JobLog]:
    """Get recent job logs."""
    return (
        session.query(JobLog)
        .filter(JobLog.job_type == job_type)
        .order_by(JobLog.started_at.desc())
        .limit(limit)
        .all()
    )
