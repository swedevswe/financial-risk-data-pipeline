# Risk.net Editorial Data Engine

[![Daily ETL](https://github.com/swedevswe/financial-risk-data-pipeline/actions/workflows/daily_etl.yml/badge.svg)](https://github.com/swedevswe/financial-risk-data-pipeline/actions)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![Vue.js 3](https://img.shields.io/badge/Vue.js-3-4FC08D)
![Docker](https://img.shields.io/badge/Docker-Ready-2496ED)

An automated ETL pipeline that ingests daily financial market data and news headlines, scores sentiment with VADER, enforces strict data quality, loads to PostgreSQL, and serves a Vue.js editorial dashboard with CSV export for analysts.

> **Built for:** Data engineering portfolio demonstrating Python, SQL, AWS, Docker, GitHub Actions CI/CD, and Vue.js — targeting editorial data teams at financial publications.

---

## Architecture

```mermaid
graph LR
    A["yfinance<br/>Daily OHLCV"] --> B["extract.py"]
    C["Yahoo RSS<br/>Headlines"] --> B
    B --> D["AWS S3<br/>Raw Data Lake"]
    D --> E["transform_load.py"]
    E --> F["VADER<br/>Sentiment Scoring"]
    E --> G["Data Quality<br/>Assertions"]
    E --> H["PostgreSQL<br/>Neon Serverless"]
    H --> I["FastAPI<br/>:8000"]
    I --> J["Vue.js Dashboard"]
    K["GitHub Actions<br/>Cron 18:00 UTC"] -.-> B
```

## Quick Start

### Docker (One Command)

```bash
docker compose up --build
```

Open http://localhost:8000 → Click **▶ Run ETL Pipeline** → Data populates.

### Local Development

```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
uvicorn src.api:app --reload
```

## Database Schema

```sql
-- Dimension: Daily market prices + risk metrics
CREATE TABLE dim_market_data (
    ticker          VARCHAR(10),
    trade_date      DATE,
    open, high, low, close, volume  FLOAT,
    daily_return    FLOAT,     -- Log return
    volatility_20d  FLOAT,     -- 20-day rolling std
    rsi_14          FLOAT,     -- Relative Strength Index
    sma_50, sma_200 FLOAT,     -- Moving averages
    UNIQUE (ticker, trade_date)
);

-- Fact: VADER-scored news headlines
CREATE TABLE fact_news_sentiment (
    ticker          VARCHAR(10),
    published_date  DATE,
    headline        TEXT,
    source          VARCHAR(100),
    vader_compound  FLOAT,     -- [-1, +1]
    vader_positive  FLOAT,
    vader_negative  FLOAT,
    vader_neutral   FLOAT
);
```

## API Endpoints

| Method | Endpoint | Description |
|:-------|:---------|:------------|
| GET | `/api/market?ticker=AAPL` | Latest OHLCV + risk metrics |
| GET | `/api/sentiment?ticker=AAPL` | Headlines + VADER scores |
| GET | `/api/download?ticker=AAPL&data_type=market` | CSV export for analysts |
| POST | `/api/pipeline/run` | Trigger ETL on demand |
| GET | `/api/tickers` | Supported ticker list |
| GET | `/docs` | Swagger UI |

## Data Quality Assurance

The pipeline enforces strict assertions before loading:

```python
assert df['close'].isnull().sum() == 0     # No NULL prices
assert (df['close'] > 0).all()              # No negative prices
assert df.duplicated(['ticker','date']).sum() == 0  # No duplicates
assert df['vader_compound'].between(-1,1).all()     # Valid sentiment range
```

Any violation **halts the pipeline** and logs the error — preventing corrupt data from reaching the database.

## CI/CD: GitHub Actions

The pipeline runs automatically at **18:00 UTC every weekday** via GitHub Actions cron:

```yaml
on:
  schedule:
    - cron: '0 18 * * 1-5'   # Mon-Fri after market close
```

AWS and database credentials are stored in GitHub Secrets — never in code.

## Tech Stack

| Layer | Technology | Purpose |
|:------|:-----------|:--------|
| Extract | yfinance, feedparser | Market data + RSS headlines |
| Transform | Pandas, VADER | Risk metrics + sentiment scoring |
| Data Lake | AWS S3 (boto3) | Raw data archival |
| Load | SQLAlchemy, PostgreSQL | Structured star-schema storage |
| API | FastAPI | JSON endpoints + CSV download |
| Frontend | Vue.js 3 (CDN) | Editorial dashboard |
| CI/CD | GitHub Actions | Automated daily runs |
| Container | Docker | Reproducible deployment |

## Author

**Swetha Sebastian** · MSc Computer Science, University of Bath (2026)
- [GitHub](https://github.com/swedevswe) · [LinkedIn](https://www.linkedin.com/in/swethasebastian)
