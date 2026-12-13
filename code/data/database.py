"""Read-only access to the project's SQLite databases."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "dataset"

DATABASES = {
    "ab_tests": "ab_tests.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "ads": "ads.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}


def database_path(name: str) -> Path:
    """Return the path for a known database."""
    if name not in DATABASES:
        raise ValueError(f"Unknown database: {name}")

    path = DATASET_DIR / DATABASES[name]
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")

    return path


@contextmanager
def connect(name: str):
    """Open a database in read-only mode."""
    path = database_path(name)
    uri = path.as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row

    try:
        yield connection
    finally:
        connection.close()


def fetch_all(name: str, sql: str, params=()):
    """Execute a parameterized query and return dictionaries."""
    with connect(name) as connection:
        rows = connection.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def fetch_one(name: str, sql: str, params=()):
    """Execute a parameterized query and return one dictionary or None."""
    with connect(name) as connection:
        row = connection.execute(sql, params).fetchone()
        return dict(row) if row is not None else None
