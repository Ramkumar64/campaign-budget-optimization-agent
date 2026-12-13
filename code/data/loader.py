"""Load marketing requests from the project CSV files."""

import csv
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATASET_DIR = PROJECT_ROOT / "dataset"

NUMERIC_FIELDS = {
    "budget_usd",
    "outcome_value_usd",
    "incentive_cost_usd",
    "secondary_limit_pct",
}


def _parse_value(field: str, value: str):
    """Convert numeric request fields while preserving empty values."""
    if field not in NUMERIC_FIELDS:
        return value

    if value is None or value.strip() == "":
        return None

    return float(value)


def load_requests(path=None):
    """Load all marketing requests as dictionaries."""
    csv_path = Path(path) if path else DATASET_DIR / "marketing_requests.csv"

    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path

    if not csv_path.is_file():
        raise FileNotFoundError(f"Request CSV not found: {csv_path}")

    with csv_path.open(
        "r", newline="", encoding="utf-8-sig"
    ) as file:
        reader = csv.DictReader(file)

        required = {
            "case_id",
            "campaign_id",
            "as_of",
            "decision_deadline",
            "budget_usd",
            "objective",
            "success_event",
            "secondary_metric",
            "secondary_operator",
            "secondary_limit_pct",
        }

        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(
                f"Request CSV is missing columns: {sorted(missing)}"
            )

        requests = []
        for row in reader:
            requests.append({
                key: _parse_value(key, value)
                for key, value in row.items()
            })

    return requests


def get_request(case_id: str, requests=None):
    """Find one request by its case ID."""
    records = requests if requests is not None else load_requests()

    for request in records:
        if request["case_id"] == case_id:
            return request

    raise KeyError(f"Case not found: {case_id}")
