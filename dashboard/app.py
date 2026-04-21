"""Streamlit dashboard for Alpha signal aggregator."""

import os
from datetime import datetime, timedelta, timezone

import streamlit as st
from sqlalchemy import func
from sqlalchemy.orm import Session

from alpha.models import Signal, StockScore, Catalyst, Alert, get_session
from alpha.config import config

# Page configuration
st.set_page_config(
    page_title="Alpha Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Title
st.title("Alpha: Stock Signal Aggregator")
st.markdown(
    "**⚠️ Research aid only, not financial advice.** Always conduct your own due diligence."
)


def get_watchlist(session: Session) -> list[str]:
    """Get list of tickers with scores."""
    from sqlalchemy import distinct

    tickers = (
        session.query(distinct(StockScore.ticker))
        .order_by(StockScore.ticker)
        .all()
    )
    return [t[0] for t in tickers]


def format_score(score: float) -> str:
    """Format score as percentage."""
    return f"{score:+.3f}"


# Sidebar
with st.sidebar:
    st.markdown("## Navigation")
    page = st.radio(
        "Select page:",
        ["Dashboard", "Watchlist", "Ticker Detail", "Top Movers", "Alerts"],
        index=0,
    )

    st.markdown("---")
    st.markdown("## Settings")
    days_lookback = st.slider("Score lookback (days)", 1, 30, 1)

# Main content
db = get_session()

if page == "Dashboard":
    st.markdown("## Overview")

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        total_signals = db.query(func.count(Signal.id)).scalar()
        st.metric("Total Signals", total_signals)

    with col2:
        unique_tickers = db.query(func.count(func.distinct(Signal.ticker))).scalar()
        st.metric("Unique Tickers", unique_tickers)

    with col3:
        unseen_alerts = db.query(func.count(Alert.id)).filter(Alert.seen == 0).scalar()
        st.metric("Unseen Alerts", unseen_alerts, delta="new" if unseen_alerts > 0 else None)

    with col4:
        today = datetime.now(timezone.utc)
        signals_today = (
            db.query(func.count(Signal.id))
            .filter(Signal.published_at >= today.replace(hour=0, minute=0, second=0, microsecond=0))
            .scalar()
        )
        st.metric("Signals Today", signals_today)

    st.markdown("---")
    st.markdown("## Recent Signals")

    signals = (
        db.query(Signal)
        .order_by(Signal.published_at.desc())
        .limit(10)
        .all()
    )

    if signals:
        for sig in signals:
            sentiment_color = "green" if (sig.sentiment_score or 0) > 0 else "red" if (sig.sentiment_score or 0) < 0 else "gray"
            st.markdown(
                f"**[{sig.ticker}]** {sig.title[:80]} "
                f"(sentiment: :{sentiment_color}[{sig.sentiment_score:.2f}])"
            )
            st.caption(f"📍 {sig.source} | {sig.published_at.strftime('%Y-%m-%d %H:%M')}")
            st.divider()
    else:
        st.info("No signals found. Run `alpha backfill --ticker AAPL` to ingest data.")

elif page == "Watchlist":
    st.markdown("## Watchlist")

    tickers = get_watchlist(db)

    if not tickers:
        st.warning("No tickers in watchlist. Compute scores first: `alpha score --ticker AAPL`")
    else:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days_lookback)

        scores_data = []
        for ticker in tickers:
            # Get latest score
            latest = (
                db.query(StockScore)
                .filter(StockScore.ticker == ticker)
                .filter(StockScore.score_date >= cutoff)
                .order_by(StockScore.composite_score.desc())
                .first()
            )

            if latest:
                # Get previous score for trend
                previous = (
                    db.query(StockScore)
                    .filter(StockScore.ticker == ticker)
                    .filter(StockScore.score_date < cutoff)
                    .order_by(StockScore.score_date.desc())
                    .first()
                )

                trend = ""
                if previous:
                    change = latest.composite_score - previous.composite_score
                    trend = "📈" if change > 0 else "📉" if change < 0 else "➡️"

                scores_data.append({
                    "Ticker": ticker,
                    "Score": format_score(latest.composite_score),
                    "Trend": trend,
                    "Sentiment": format_score(latest.sentiment_trend or 0),
                    "Recency": f"{latest.recency_weight:.2f}" if latest.recency_weight else "N/A",
                    "Volume": f"{latest.signal_count}" if latest.signal_count else "0",
                    "Updated": latest.score_date.strftime("%Y-%m-%d %H:%M"),
                })

        if scores_data:
            import pandas as pd

            df = pd.DataFrame(scores_data)
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No scores found in lookback period.")

elif page == "Ticker Detail":
    st.markdown("## Ticker Detail")

    tickers = get_watchlist(db)
    if not tickers:
        st.warning("No tickers available. Ingest and score data first.")
    else:
        selected_ticker = st.selectbox("Select ticker:", tickers)

        if selected_ticker:
            # Tabs for different views
            tab1, tab2, tab3 = st.tabs(["Signals", "Catalysts", "Score History"])

            with tab1:
                st.markdown(f"### Recent Signals for {selected_ticker}")
                signals = (
                    db.query(Signal)
                    .filter(Signal.ticker == selected_ticker)
                    .order_by(Signal.published_at.desc())
                    .limit(20)
                    .all()
                )

                if signals:
                    for sig in signals:
                        sentiment_color = "green" if (sig.sentiment_score or 0) > 0 else "red" if (sig.sentiment_score or 0) < 0 else "gray"
                        with st.expander(
                            f"[{sig.source}] {sig.title[:60]}... "
                            f"(sentiment: :{sentiment_color}[{sig.sentiment_score:.2f}])"
                        ):
                            st.write(sig.text_snippet or "No snippet")
                            st.markdown(f"[Read more]({sig.url})")
                            st.caption(f"Published: {sig.published_at.strftime('%Y-%m-%d %H:%M')}")
                else:
                    st.info("No signals found for this ticker.")

            with tab2:
                st.markdown(f"### Catalysts for {selected_ticker}")
                catalysts = (
                    db.query(Catalyst)
                    .filter(Catalyst.ticker == selected_ticker)
                    .order_by(Catalyst.catalyst_date.desc().nulls_last())
                    .all()
                )

                if catalysts:
                    for cat in catalysts:
                        date_str = cat.catalyst_date.strftime("%Y-%m-%d") if cat.catalyst_date else "TBD"
                        confidence_pct = int(cat.confidence * 100)
                        st.markdown(
                            f"**[{cat.catalyst_type.upper()}]** {date_str} "
                            f"(confidence: {confidence_pct}%)"
                        )
                        st.write(cat.description)
                        st.divider()
                else:
                    st.info("No catalysts found. Run extraction: `alpha extract-catalysts --ticker {selected_ticker}`")

            with tab3:
                st.markdown(f"### Score History for {selected_ticker}")
                cutoff = datetime.now(timezone.utc) - timedelta(days=30)
                scores = (
                    db.query(StockScore)
                    .filter(StockScore.ticker == selected_ticker)
                    .filter(StockScore.score_date >= cutoff)
                    .order_by(StockScore.score_date)
                    .all()
                )

                if scores:
                    import pandas as pd

                    df_scores = pd.DataFrame([
                        {
                            "Date": s.score_date.strftime("%Y-%m-%d"),
                            "Composite Score": s.composite_score,
                            "Sentiment": s.sentiment_trend or 0,
                            "Recency": s.recency_weight or 0,
                            "Volume": s.mention_volume or 0,
                        }
                        for s in scores
                    ])

                    st.line_chart(
                        df_scores.set_index("Date")[["Composite Score", "Sentiment"]],
                        use_container_width=True,
                    )

                    st.dataframe(df_scores, use_container_width=True, hide_index=True)
                else:
                    st.info("No score history available.")

elif page == "Top Movers":
    st.markdown("## Top Movers (Last 24h)")

    cutoff = datetime.now(timezone.utc) - timedelta(days=1)

    # Get top scores
    top_scores = (
        db.query(
            StockScore.ticker,
            func.max(StockScore.composite_score).label("score"),
        )
        .filter(StockScore.score_date >= cutoff)
        .group_by(StockScore.ticker)
        .order_by(func.max(StockScore.composite_score).desc())
        .limit(10)
        .all()
    )

    if top_scores:
        import pandas as pd

        data = [{"Rank": i + 1, "Ticker": t, "Score": format_score(s)} for i, (t, s) in enumerate(top_scores)]
        df = pd.DataFrame(data)
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No scores found in last 24 hours.")

elif page == "Alerts":
    st.markdown("## Alerts")

    col1, col2 = st.columns([3, 1])

    with col2:
        filter_seen = st.radio("Show:", ["All", "Unseen Only"], index=1)

    query = db.query(Alert)
    if filter_seen == "Unseen Only":
        query = query.filter(Alert.seen == 0)

    alert_list = (
        query.order_by(Alert.created_at.desc())
        .limit(50)
        .all()
    )

    if alert_list:
        for alert in alert_list:
            col1, col2 = st.columns([4, 1])

            with col1:
                seen_badge = "✅" if alert.seen else "🔴"
                st.markdown(
                    f"{seen_badge} **[{alert.ticker}]** "
                    f"{alert.created_at.strftime('%Y-%m-%d %H:%M')}"
                )
                st.write(alert.message)

            with col2:
                if not alert.seen:
                    if st.button("Mark seen", key=f"alert_{alert.id}"):
                        alert.seen = 1
                        db.commit()
                        st.rerun()

            st.divider()
    else:
        st.success("No alerts!" if filter_seen == "Unseen Only" else "No alerts found.")

db.close()

# Footer
st.markdown("---")
st.markdown("**Alpha v0.1.0** — Research aid, not financial advice.")
