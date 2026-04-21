"""Tests for FastAPI endpoints."""

import os
import tempfile

import pytest
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from alpha.api import app
from alpha.models import Base, Signal


@pytest.fixture
def test_db():
    """Create an isolated SQLite database on disk for each API test."""
    fd, db_path = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)

    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    session = SessionLocal()
    yield session
    session.rollback()
    Base.metadata.drop_all(engine)
    engine.dispose()
    try:
        os.unlink(db_path)
    except OSError:
        pass


@pytest.fixture
def client(test_db):
    """Create FastAPI test client."""
    from alpha.api import get_db

    def override_get_db():
        return test_db

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app)


def test_health_check(client):
    """Test health check endpoint."""
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_list_signals_empty(client):
    """Test listing signals when database is empty."""
    response = client.get("/signals")
    assert response.status_code == 200
    assert response.json() == []


def test_list_signals_with_data(client, test_db):
    """Test listing signals with data."""
    signal = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple News",
        text_snippet="Apple announced new product",
        url="https://example.com/apple",
        sentiment_score=0.5,
        published_at=datetime.now(timezone.utc),
    )
    test_db.add(signal)
    test_db.commit()

    response = client.get("/signals")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["ticker"] == "AAPL"
    assert data[0]["sentiment_score"] == 0.5


def test_list_signals_filter_by_ticker(client, test_db):
    """Test filtering signals by ticker."""
    signal1 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple News",
        url="https://example.com/apple",
        published_at=datetime.now(timezone.utc),
    )
    signal2 = Signal(
        ticker="TSLA",
        source="rss:test",
        title="Tesla News",
        url="https://example.com/tesla",
        published_at=datetime.now(timezone.utc),
    )
    test_db.add_all([signal1, signal2])
    test_db.commit()

    response = client.get("/signals?ticker=AAPL")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["ticker"] == "AAPL"


def test_get_signal_by_id(client, test_db):
    """Test retrieving a signal by ID."""
    signal = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple News",
        url="https://example.com/apple",
        published_at=datetime.now(timezone.utc),
    )
    test_db.add(signal)
    test_db.commit()

    response = client.get(f"/signals/{signal.id}")
    assert response.status_code == 200
    data = response.json()
    assert data["ticker"] == "AAPL"


def test_get_signal_not_found(client):
    """Test retrieving non-existent signal."""
    response = client.get("/signals/999")
    assert response.status_code == 404


def test_stats_endpoint(client, test_db):
    """Test statistics endpoint."""
    signal1 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple News",
        url="https://example.com/apple",
        published_at=datetime.now(timezone.utc),
    )
    signal2 = Signal(
        ticker="AAPL",
        source="rss:test",
        title="Apple News 2",
        url="https://example.com/apple2",
        published_at=datetime.now(timezone.utc),
    )
    signal3 = Signal(
        ticker="TSLA",
        source="reddit:test",
        title="Tesla News",
        url="https://example.com/tesla",
        published_at=datetime.now(timezone.utc),
    )
    test_db.add_all([signal1, signal2, signal3])
    test_db.commit()

    response = client.get("/stats")
    assert response.status_code == 200
    data = response.json()
    assert data["total_signals"] == 3
    assert data["unique_tickers"] == 2
    assert data["unique_sources"] == 2
    assert data["signals_by_ticker"]["AAPL"] == 2
    assert data["signals_by_ticker"]["TSLA"] == 1
