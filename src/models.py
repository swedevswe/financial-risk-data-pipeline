"""
SQLAlchemy ORM Models — dim_market_data and fact_news_sentiment.

Uses the star-schema naming convention expected in editorial data teams:
  - dim_market_data: Dimension table of daily OHLCV prices + technical metrics
  - fact_news_sentiment: Fact table of scored news headlines with VADER sentiment

Compatible with PostgreSQL (Neon/Supabase) and SQLite (local dev).
"""
from __future__ import annotations
from datetime import datetime, date

from sqlalchemy import (
    create_engine, Column, Integer, Float, String, Date, DateTime,
    Text, UniqueConstraint, Index,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.config import DATABASE_URL


class Base(DeclarativeBase):
    pass


class DimMarketData(Base):
    """Daily OHLCV market data with risk metrics per ticker."""
    __tablename__ = "dim_market_data"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticker = Column(String(10), nullable=False, index=True)
    trade_date = Column(Date, nullable=False, index=True)
    open = Column(Float, nullable=False)
    high = Column(Float, nullable=False)
    low = Column(Float, nullable=False)
    close = Column(Float, nullable=False)
    volume = Column(Float, nullable=False)
    # Risk metrics
    daily_return = Column(Float)
    volatility_20d = Column(Float)      # 20-day rolling std of returns
    rsi_14 = Column(Float)
    sma_50 = Column(Float)
    sma_200 = Column(Float)
    # Metadata
    ingested_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("ticker", "trade_date", name="uq_market_ticker_date"),
    )


class FactNewsSentiment(Base):
    """News headline with VADER sentiment scoring."""
    __tablename__ = "fact_news_sentiment"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ticker = Column(String(10), nullable=False, index=True)
    published_date = Column(Date, nullable=False, index=True)
    headline = Column(Text, nullable=False)
    source = Column(String(100))
    vader_compound = Column(Float, nullable=False)
    vader_positive = Column(Float)
    vader_negative = Column(Float)
    vader_neutral = Column(Float)
    # Metadata
    ingested_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_sentiment_ticker_date", "ticker", "published_date"),
    )


# ── Engine & Session Factory ──

def get_engine(url: str = DATABASE_URL):
    """Create a SQLAlchemy engine from the configured URL."""
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(url, echo=False, connect_args=connect_args)


def init_db(url: str = DATABASE_URL) -> sessionmaker:
    """Create all tables and return a session factory."""
    engine = get_engine(url)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)
