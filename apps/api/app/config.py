import os
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy.engine import URL, make_url

ROOT = Path(__file__).resolve().parents[3]


def database_url() -> URL:
    key = "UNICARE_DATABASE_URL"
    value = os.environ.get(key) or dotenv_values(ROOT / ".env").get(key)
    if not value:
        raise ValueError(f"Missing {key}")
    url = make_url(value)
    if url.drivername != "postgresql+psycopg":
        raise ValueError("Expected a PostgreSQL URL using psycopg")
    return url
