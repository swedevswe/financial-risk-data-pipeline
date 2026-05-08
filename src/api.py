"""
FastAPI Serving Layer — Editorial Data API.

Serves the transformed market data and sentiment scores to the Vue.js
editorial dashboard. Designed for a Risk.net-style editorial team:
  - /api/market?ticker=AAPL — Latest market data with risk metrics
  - /api/sentiment?ticker=AAPL — Aggregated daily sentiment scores
  - /api/download?ticker=AAPL — CSV export for analysts
  - /api/pipeline/run — Trigger the ETL pipeline on demand

Author: Swetha Sebastian
"""
from __future__ import annotations
import io
import logging
from datetime import date, datetime
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from src.config import API_HOST, API_PORT, CORS_ORIGINS, TICKERS
from src.models import DimMarketData, FactNewsSentiment, init_db

log = logging.getLogger(__name__)

# ── App ──

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise the database on startup."""
    log.info("Initialising database...")
    app.state.SessionFactory = init_db()
    log.info("Risk.net Editorial Data Engine ready")
    yield
    log.info("Shutting down")


app = FastAPI(
    title="Risk.net Editorial Data Engine",
    description=(
        "Automated ETL pipeline serving daily financial market data and "
        "VADER sentiment scores for S&P 500 Technology stocks. "
        "Designed for editorial teams at financial publications."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve the Vue.js frontend
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ── Endpoints ──

@app.get("/")
async def root():
    """Serve the Vue.js dashboard or API info."""
    index = FRONTEND_DIR / "index.html"
    if index.exists():
        return FileResponse(str(index))
    return {
        "name": "Risk.net Editorial Data Engine",
        "version": "1.0.0",
        "endpoints": {
            "market": "/api/market?ticker=AAPL",
            "sentiment": "/api/sentiment?ticker=AAPL",
            "download": "/api/download?ticker=AAPL&format=csv",
            "tickers": "/api/tickers",
            "pipeline": "/api/pipeline/run",
            "docs": "/docs",
        },
    }


@app.get("/api/tickers")
async def get_tickers():
    """Return the list of supported tickers."""
    return {"tickers": TICKERS}


@app.get("/api/market")
async def get_market(
    ticker: str = Query("AAPL", description="Stock ticker"),
    limit: int = Query(30, ge=1, le=365, description="Max rows"),
):
    """
    Latest market data with risk metrics for a ticker.

    Returns OHLCV prices plus daily_return, volatility_20d, RSI-14,
    SMA-50, and SMA-200.
    """
    ticker = ticker.upper()
    session = app.state.SessionFactory()
    try:
        rows = (
            session.query(DimMarketData)
            .filter(DimMarketData.ticker == ticker)
            .order_by(DimMarketData.trade_date.desc())
            .limit(limit)
            .all()
        )
        return {
            "ticker": ticker,
            "count": len(rows),
            "data": [
                {
                    "date": str(r.trade_date),
                    "open": r.open,
                    "high": r.high,
                    "low": r.low,
                    "close": r.close,
                    "volume": r.volume,
                    "daily_return": round(r.daily_return, 6) if r.daily_return else None,
                    "volatility_20d": round(r.volatility_20d, 6) if r.volatility_20d else None,
                    "rsi_14": round(r.rsi_14, 2) if r.rsi_14 else None,
                    "sma_50": round(r.sma_50, 2) if r.sma_50 else None,
                    "sma_200": round(r.sma_200, 2) if r.sma_200 else None,
                }
                for r in rows
            ],
        }
    finally:
        session.close()


@app.get("/api/sentiment")
async def get_sentiment(
    ticker: str = Query("AAPL", description="Stock ticker"),
    limit: int = Query(50, ge=1, le=500, description="Max rows"),
):
    """
    Recent news sentiment scores for a ticker.

    Returns individual headline scores and daily aggregates.
    """
    ticker = ticker.upper()
    session = app.state.SessionFactory()
    try:
        rows = (
            session.query(FactNewsSentiment)
            .filter(FactNewsSentiment.ticker == ticker)
            .order_by(FactNewsSentiment.published_date.desc())
            .limit(limit)
            .all()
        )

        # Compute daily aggregate
        from collections import defaultdict
        daily = defaultdict(list)
        for r in rows:
            daily[str(r.published_date)].append(r.vader_compound)

        daily_agg = [
            {"date": d, "avg_compound": round(sum(v) / len(v), 4), "n_articles": len(v)}
            for d, v in sorted(daily.items(), reverse=True)
        ]

        return {
            "ticker": ticker,
            "total_headlines": len(rows),
            "daily_aggregate": daily_agg,
            "headlines": [
                {
                    "date": str(r.published_date),
                    "headline": r.headline,
                    "source": r.source,
                    "vader_compound": round(r.vader_compound, 4),
                    "vader_positive": round(r.vader_positive, 4) if r.vader_positive else 0,
                    "vader_negative": round(r.vader_negative, 4) if r.vader_negative else 0,
                }
                for r in rows
            ],
        }
    finally:
        session.close()


@app.get("/api/download")
async def download_csv(
    ticker: str = Query("AAPL", description="Stock ticker"),
    data_type: str = Query("market", description="'market' or 'sentiment'"),
):
    """
    Download data as CSV for analysts.

    This endpoint lets editorial team members export structured data
    for offline analysis in Excel or Jupyter notebooks.
    """
    import pandas as pd

    ticker = ticker.upper()
    session = app.state.SessionFactory()
    try:
        if data_type == "market":
            rows = (
                session.query(DimMarketData)
                .filter(DimMarketData.ticker == ticker)
                .order_by(DimMarketData.trade_date.desc())
                .all()
            )
            df = pd.DataFrame([{
                "date": r.trade_date, "open": r.open, "high": r.high,
                "low": r.low, "close": r.close, "volume": r.volume,
                "daily_return": r.daily_return, "volatility_20d": r.volatility_20d,
                "rsi_14": r.rsi_14, "sma_50": r.sma_50, "sma_200": r.sma_200,
            } for r in rows])
        elif data_type == "sentiment":
            rows = (
                session.query(FactNewsSentiment)
                .filter(FactNewsSentiment.ticker == ticker)
                .order_by(FactNewsSentiment.published_date.desc())
                .all()
            )
            df = pd.DataFrame([{
                "date": r.published_date, "headline": r.headline,
                "source": r.source, "vader_compound": r.vader_compound,
            } for r in rows])
        else:
            raise HTTPException(400, "data_type must be 'market' or 'sentiment'")

        buf = io.StringIO()
        df.to_csv(buf, index=False)
        buf.seek(0)

        filename = f"{ticker}_{data_type}_{date.today().isoformat()}.csv"
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )
    finally:
        session.close()


@app.post("/api/pipeline/run")
async def trigger_pipeline():
    """
    Manually trigger the ETL pipeline.

    Runs extract → transform → load in sequence and returns a summary.
    """
    from src.extract import extract_market_data, extract_news_headlines, save_raw
    from src.s3 import upload_to_s3
    from src.transform_load import run_pipeline

    try:
        # Extract
        market_df = extract_market_data()
        news_df = extract_news_headlines()

        # Save raw + upload to S3
        paths = save_raw(market_df, news_df)
        for p in paths.values():
            upload_to_s3(p)

        # Transform & Load
        summary = run_pipeline(market_df, news_df)
        return {"status": "success", **summary}

    except Exception as e:
        log.error("Pipeline failed: %s", e)
        raise HTTPException(500, f"Pipeline error: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    uvicorn.run(app, host=API_HOST, port=API_PORT)
