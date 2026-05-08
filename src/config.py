"""
Configuration — Environment variables and settings.

All secrets (AWS keys, DB URL) are loaded from environment variables
or a .env file, never hardcoded. Falls back to local SQLite for
zero-config development.
"""
from __future__ import annotations
import os
from pathlib import Path

# ── Paths ──
PROJECT_ROOT = Path(__file__).parent.parent
DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
DATA_RAW.mkdir(parents=True, exist_ok=True)
DATA_PROCESSED.mkdir(parents=True, exist_ok=True)

# ── Tickers (S&P 500 Technology — from the dissertation) ──
TICKERS = ["AAPL", "MSFT", "NVDA", "GOOGL", "META", "AMZN"]

# ── Database ──
# Neon Postgres in production, SQLite locally
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{PROJECT_ROOT / 'risknet.db'}"
)

# ── AWS S3 ──
AWS_ACCESS_KEY = os.getenv("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_KEY = os.getenv("AWS_SECRET_ACCESS_KEY", "")
AWS_REGION = os.getenv("AWS_REGION", "eu-west-2")
S3_BUCKET = os.getenv("S3_BUCKET", "risknet-raw-datalake")
USE_S3 = bool(AWS_ACCESS_KEY and AWS_SECRET_KEY)

# ── API Server ──
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8000"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:8000").split(",")
