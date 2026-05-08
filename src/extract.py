"""
Data Extraction — yfinance OHLCV + Yahoo Finance RSS headlines.

Extracts raw financial data from two free sources:
  1. yfinance: Daily OHLCV prices for the 6 S&P 500 Tech tickers
  2. Yahoo Finance RSS: Recent news headlines tagged by ticker

Outputs are saved as timestamped JSON/CSV files to data/raw/ and
optionally uploaded to AWS S3 for the data lake tier.
"""
from __future__ import annotations
import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
import yfinance as yf

from src.config import TICKERS, DATA_RAW

log = logging.getLogger(__name__)

# Yahoo Finance RSS feeds per ticker
RSS_TEMPLATE = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"


def extract_market_data(tickers: list[str] = TICKERS, days: int = 7) -> pd.DataFrame:
    """
    Fetch daily OHLCV data for the specified tickers via yfinance.

    Args:
        tickers: List of stock ticker symbols.
        days: Number of calendar days of history to fetch.

    Returns:
        DataFrame with columns: ticker, date, open, high, low, close, volume.
    """
    log.info("Extracting %d days of OHLCV for %s", days, tickers)
    end = datetime.now()
    start = end - timedelta(days=days)

    frames = []
    for t in tickers:
        try:
            data = yf.download(
                t, start=start.strftime("%Y-%m-%d"), end=end.strftime("%Y-%m-%d"),
                interval="1d", auto_adjust=True, progress=False,
            )
            if data.empty:
                log.warning("No data for %s", t)
                continue

            # Handle multi-level columns
            if isinstance(data.columns, pd.MultiIndex):
                data.columns = data.columns.get_level_values(0)

            data.columns = [c.lower() for c in data.columns]
            data = data.reset_index()

            # Normalise date column
            date_col = [c for c in data.columns if "date" in c.lower()]
            if date_col:
                data = data.rename(columns={date_col[0]: "date"})

            data["ticker"] = t
            data["date"] = pd.to_datetime(data["date"]).dt.date
            frames.append(data[["ticker", "date", "open", "high", "low", "close", "volume"]])
        except Exception as e:
            log.error("Failed to fetch %s: %s", t, e)

    if not frames:
        raise RuntimeError("No market data extracted for any ticker")

    result = pd.concat(frames, ignore_index=True)
    log.info("Extracted %d market rows across %d tickers", len(result), len(tickers))
    return result


def extract_news_headlines(tickers: list[str] = TICKERS) -> pd.DataFrame:
    """
    Fetch recent news headlines from Yahoo Finance RSS feeds.

    Uses feedparser to parse RSS XML. Falls back gracefully if
    a feed is unavailable.

    Returns:
        DataFrame with columns: ticker, published_date, headline, source.
    """
    import feedparser

    log.info("Extracting news headlines for %s", tickers)
    rows = []

    for t in tickers:
        url = RSS_TEMPLATE.format(ticker=t)
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries:
                pub = entry.get("published_parsed")
                if pub:
                    pub_date = datetime(*pub[:6]).date()
                else:
                    pub_date = datetime.now().date()

                rows.append({
                    "ticker": t,
                    "published_date": pub_date,
                    "headline": entry.get("title", "").strip(),
                    "source": entry.get("source", {}).get("title", "Yahoo Finance"),
                })
        except Exception as e:
            log.warning("RSS feed failed for %s: %s", t, e)

    if not rows:
        log.warning("No headlines extracted — feeds may be unavailable")
        return pd.DataFrame(columns=["ticker", "published_date", "headline", "source"])

    result = pd.DataFrame(rows)
    log.info("Extracted %d headlines across %d tickers", len(result), len(tickers))
    return result


def save_raw(market_df: pd.DataFrame, news_df: pd.DataFrame) -> dict[str, Path]:
    """Save raw extracts to data/raw/ with timestamps."""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    market_path = DATA_RAW / f"market_{ts}.csv"
    news_path = DATA_RAW / f"news_{ts}.json"

    market_df.to_csv(market_path, index=False)
    news_df.to_json(news_path, orient="records", date_format="iso", indent=2)

    log.info("Raw data saved: %s, %s", market_path.name, news_path.name)
    return {"market": market_path, "news": news_path}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    market = extract_market_data()
    news = extract_news_headlines()
    paths = save_raw(market, news)
    print(f"Market: {len(market)} rows → {paths['market']}")
    print(f"News:   {len(news)} rows → {paths['news']}")
