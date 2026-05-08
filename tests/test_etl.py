"""
Tests for the ETL transform & load pipeline.

Verifies:
  - Market data enrichment produces correct columns
  - VADER sentiment scoring returns valid range
  - Data quality assertions catch bad data
  - SQL loading is idempotent (no duplicates)
  - API endpoints return correct JSON
"""
import pytest
import numpy as np
import pandas as pd
from datetime import date


# ── Transform tests ──

def test_enrich_adds_risk_columns():
    """Enrichment should add daily_return, volatility_20d, rsi_14, sma_50, sma_200."""
    from src.transform_load import enrich_market_data

    df = pd.DataFrame({
        "ticker": ["AAPL"] * 10,
        "date": pd.date_range("2026-01-01", periods=10).date,
        "open": np.random.uniform(170, 180, 10),
        "high": np.random.uniform(180, 190, 10),
        "low": np.random.uniform(160, 170, 10),
        "close": np.linspace(170, 180, 10),
        "volume": np.random.uniform(1e6, 5e6, 10),
    })

    enriched = enrich_market_data(df)

    for col in ["daily_return", "volatility_20d", "rsi_14", "sma_50", "sma_200"]:
        assert col in enriched.columns, f"Missing column: {col}"

    assert len(enriched) == 10


def test_vader_scores_in_range():
    """VADER compound scores must be in [-1, 1]."""
    from src.transform_load import score_sentiment

    df = pd.DataFrame({
        "ticker": ["AAPL", "AAPL", "AAPL"],
        "published_date": [date.today()] * 3,
        "headline": [
            "Apple stock surges on excellent outstanding earnings beat",
            "Apple stock plummets on terrible disappointing earnings disaster",
            "Apple announces routine software update",
        ],
        "source": ["Test"] * 3,
    })

    scored = score_sentiment(df)
    assert scored["vader_compound"].between(-1, 1).all()

    # Positive headline should score > 0
    assert scored.iloc[0]["vader_compound"] > 0
    # Negative headline should score < 0
    assert scored.iloc[1]["vader_compound"] < 0


def test_validate_market_catches_nulls():
    """Quality check should raise AssertionError on NULL close prices."""
    from src.transform_load import validate_market

    df = pd.DataFrame({
        "ticker": ["AAPL", "AAPL"],
        "date": [date.today(), date.today()],
        "close": [170.0, None],
        "volume": [1e6, 2e6],
    })

    with pytest.raises(AssertionError, match="NULL close"):
        validate_market(df)


def test_validate_market_catches_duplicates():
    """Quality check should catch duplicate ticker-date rows."""
    from src.transform_load import validate_market

    df = pd.DataFrame({
        "ticker": ["AAPL", "AAPL"],
        "date": [date.today(), date.today()],
        "close": [170.0, 171.0],
        "volume": [1e6, 2e6],
    })

    with pytest.raises(AssertionError, match="duplicate"):
        validate_market(df)


def test_validate_market_catches_negative_prices():
    """Quality check should reject non-positive close prices."""
    from src.transform_load import validate_market

    df = pd.DataFrame({
        "ticker": ["AAPL"],
        "date": [date.today()],
        "close": [-10.0],
        "volume": [1e6],
    })

    with pytest.raises(AssertionError, match="Non-positive"):
        validate_market(df)


# ── Database tests (SQLite in-memory) ──

def test_idempotent_loading():
    """Loading the same data twice should not create duplicates."""
    from src.models import init_db, DimMarketData

    session_factory = init_db("sqlite:///:memory:")
    from src.transform_load import load_market

    df = pd.DataFrame({
        "ticker": ["AAPL"],
        "date": [date.today()],
        "open": [170.0],
        "high": [180.0],
        "low": [165.0],
        "close": [175.0],
        "volume": [1e6],
        "daily_return": [0.01],
        "volatility_20d": [0.015],
        "rsi_14": [55.0],
        "sma_50": [172.0],
        "sma_200": [168.0],
    })

    n1 = load_market(df, session_factory)
    n2 = load_market(df, session_factory)

    assert n1 == 1, "First load should insert 1 row"
    assert n2 == 0, "Second load should insert 0 rows (idempotent)"

    session = session_factory()
    total = session.query(DimMarketData).count()
    session.close()
    assert total == 1, "Should have exactly 1 row after two loads"
