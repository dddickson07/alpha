"""Pytest configuration and fixtures."""

import os
import tempfile
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import alpha.models as models_module
from alpha.models import Base


@pytest.fixture(scope="function")
def test_db_engine():
    """
    Create an isolated SQLite database engine per test function.

    Patches the module-level engine in alpha.models so that all code
    that imports get_session() or SessionLocal uses the test engine,
    not the production Postgres engine.
    """
    fd, db_path = tempfile.mkstemp(suffix=".sqlite3")
    os.close(fd)

    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)

    # Patch module-level engine and SessionLocal so get_session() returns test sessions
    TestSessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

    with patch.object(models_module, "engine", engine), \
         patch.object(models_module, "SessionLocal", TestSessionLocal):
        yield engine

    Base.metadata.drop_all(engine)
    engine.dispose()
    try:
        os.unlink(db_path)
    except OSError:
        pass


@pytest.fixture
def test_session(test_db_engine):
    """Create a new database session for each test."""
    TestSession = sessionmaker(bind=test_db_engine, expire_on_commit=False)
    session = TestSession()
    yield session
    session.rollback()
    session.close()
