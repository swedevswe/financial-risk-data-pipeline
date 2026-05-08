"""
Transform & Load — VADER sentiment scoring + data quality + SQL loading.

The core ETL transformation layer. Takes raw market and news data, applies:
  1. Technical risk metrics (daily returns, 20-day volatility, RSI-14, SMAs)
  2. VADER sentiment scoring (reused from dissertation Chapter 3.6)
  3. Strict data quality assertions — halts the pipeline on any violation
  4. Upsert-safe loading to PostgreSQL/SQLite

This is the "secret weapon" — proves the dissertation's NLP pipeline
applies directly to data engineering for financial editorial teams.
"""
from __future__ import annotations
import logging
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.config import DATABASE_URL
from src.models import DimMarketData, FactNewsSentiment, init_db, get_engine

log = logging.getLogger(__name__)


# ── Technical Indicators (from dissertation) ──

def _rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI-14 — identical to dissertation src/features/technical_indicators.py."""
    delta = close.diff()
    up = delta.clip(lower=0.0)
    down = -delta.clip(upper=0.0)
    roll_up = up.ewm(alpha=1 / n, adjust=False).mean()
    roll_down = down.ewm(alpha=1 / n, adjust=False).mean()
    rs = roll_up / roll_down.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def enrich_market_data(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add risk metrics to raw OHLCV data.

    Computes per-ticker:
      - daily_return: log return
      - volatility_20d: 20-day rolling std of daily returns
      - rsi_14: Relative Strength Index
      - sma_50, sma_200: Simple Moving Averages
    """
    enriched = []
    for ticker, group in df.groupby("ticker"):
        g = group.sort_values("date").copy()
        g["daily_return"] = np.log(g["close"] / g["close"].shift(1))
        g["volatility_20d"] = g["daily_return"].rolling(20, min_periods=1).std()
        g["rsi_14"] = _rsi(g["close"], 14)
        g["sma_50"] = g["close"].rolling(50, min_periods=1).mean()
        g["sma_200"] = g["close"].rolling(200, min_periods=1).mean()
        enriched.append(g)

    result = pd.concat(enriched, ignore_index=True)
    log.info("Enriched market data: %d rows with risk metrics", len(result))
    return result


# ── VADER Sentiment (from dissertation Chapter 3.6) ──

def score_sentiment(df: pd.DataFrame) -> pd.DataFrame:
    """
    Apply VADER sentiment scoring to news headlines.

    Reuses the VADER lexicon scorer from the dissertation's sentiment
    pipeline (src/features/sentiment.py). Returns the compound, positive,
    negative, and neutral scores per headline.
    """
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    sia = SentimentIntensityAnalyzer()
    scores = df["headline"].apply(lambda t: sia.polarity_scores(str(t)))
    df = df.copy()
    df["vader_compound"] = scores.apply(lambda s: s["compound"])
    df["vader_positive"] = scores.apply(lambda s: s["pos"])
    df["vader_negative"] = scores.apply(lambda s: s["neg"])
    df["vader_neutral"] = scores.apply(lambda s: s["neu"])

    log.info("Scored %d headlines with VADER sentiment", len(df))
    return df


# ── Data Quality Assertions ──

def validate_market(df: pd.DataFrame) -> None:
    """
    Strict data quality checks on market data.
    Halts the pipeline if any assertion fails.
    """
    assert len(df) > 0, "Market data is empty"
    assert df["close"].isnull().sum() == 0, "NULL close prices detected"
    assert df["volume"].isnull().sum() == 0, "NULL volumes detected"
    assert (df["close"] > 0).all(), "Non-positive close prices detected"
    assert (df["volume"] >= 0).all(), "Negative volumes detected"
    assert df["ticker"].nunique() > 0, "No tickers in data"

    # Check for duplicate rows
    dupes = df.duplicated(subset=["ticker", "date"]).sum()
    assert dupes == 0, f"{dupes} duplicate ticker-date rows detected"

    log.info("✓ Market data quality: PASSED (%d rows, %d tickers)",
             len(df), df["ticker"].nunique())


def validate_sentiment(df: pd.DataFrame) -> None:
    """Strict data quality checks on sentiment data."""
    if len(df) == 0:
        log.warning("No sentiment data to validate (may be off-market hours)")
        return

    assert df["vader_compound"].between(-1, 1).all(), "VADER compound out of [-1, 1]"
    assert df["headline"].str.len().min() > 0, "Empty headlines detected"

    log.info("✓ Sentiment data quality: PASSED (%d rows)", len(df))


# ── SQL Loading ──

def load_market(df: pd.DataFrame, session_factory) -> int:
    """
    Load enriched market data to dim_market_data.

    Uses INSERT ... ON CONFLICT DO NOTHING to safely handle
    duplicate runs (idempotent pipeline).
    """
    session = session_factory()
    loaded = 0
    try:
        for _, row in df.iterrows():
            # Check for existing record
            existing = session.query(DimMarketData).filter_by(
                ticker=row["ticker"],
                trade_date=row["date"],
            ).first()

            if existing:
                continue

            record = DimMarketData(
                ticker=row["ticker"],
                trade_date=row["date"],
                open=row["open"],
                high=row["high"],
                low=row["low"],
                close=row["close"],
                volume=row["volume"],
                daily_return=row.get("daily_return"),
                volatility_20d=row.get("volatility_20d"),
                rsi_14=row.get("rsi_14"),
                sma_50=row.get("sma_50"),
                sma_200=row.get("sma_200"),
            )
            session.add(record)
            loaded += 1

        session.commit()
        log.info("Loaded %d new market rows (skipped %d existing)", loaded, len(df) - loaded)
        return loaded
    except Exception as e:
        session.rollback()
        log.error("Market load failed: %s", e)
        raise
    finally:
        session.close()


def load_sentiment(df: pd.DataFrame, session_factory) -> int:
    """Load scored headlines to fact_news_sentiment."""
    if df.empty:
        return 0

    session = session_factory()
    loaded = 0
    try:
        for _, row in df.iterrows():
            record = FactNewsSentiment(
                ticker=row["ticker"],
                published_date=row["published_date"],
                headline=row["headline"],
                source=row.get("source", ""),
                vader_compound=row["vader_compound"],
                vader_positive=row.get("vader_positive"),
                vader_negative=row.get("vader_negative"),
                vader_neutral=row.get("vader_neutral"),
            )
            session.add(record)
            loaded += 1

        session.commit()
        log.info("Loaded %d sentiment rows", loaded)
        return loaded
    except Exception as e:
        session.rollback()
        log.error("Sentiment load failed: %s", e)
        raise
    finally:
        session.close()


# ── Pipeline Orchestrator ──

def run_pipeline(market_df: pd.DataFrame, news_df: pd.DataFrame) -> dict:
    """
    Execute the full Transform & Load pipeline.

    Steps:
      1. Enrich market data with risk metrics
      2. Score headlines with VADER sentiment
      3. Validate data quality (strict assertions)
      4. Load to SQL database

    Returns summary dict with row counts.
    """
    log.info("=" * 60)
    log.info("TRANSFORM & LOAD PIPELINE — %s", datetime.now().isoformat())
    log.info("=" * 60)

    # 1. Enrich
    market_enriched = enrich_market_data(market_df)

    # 2. Score sentiment
    news_scored = score_sentiment(news_df) if not news_df.empty else news_df

    # 3. Validate
    validate_market(market_enriched)
    validate_sentiment(news_scored)

    # 4. Load
    session_factory = init_db()
    market_loaded = load_market(market_enriched, session_factory)
    sentiment_loaded = load_sentiment(news_scored, session_factory)

    summary = {
        "market_rows_processed": len(market_enriched),
        "market_rows_loaded": market_loaded,
        "sentiment_rows_processed": len(news_scored),
        "sentiment_rows_loaded": sentiment_loaded,
        "timestamp": datetime.now().isoformat(),
    }

    log.info("=" * 60)
    log.info("PIPELINE COMPLETE: %s", summary)
    log.info("=" * 60)
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    from src.extract import extract_market_data, extract_news_headlines
    market = extract_market_data()
    news = extract_news_headlines()
    run_pipeline(market, news)
