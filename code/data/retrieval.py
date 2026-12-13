"""Case-level evidence retrieval across the project's SQLite databases."""

from data.database import fetch_all
from pathlib import Path
import re

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BRIEFS_DIR = PROJECT_ROOT / "dataset" / "campaign_briefs"


def _slug(value):
    value = (value or "").lower().replace("at&t", "att")
    value = value.replace("&", "and").replace("’", "").replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", value).strip("-")


def _select_by_ids(database, table, column, values, extra_sql="", extra_params=()):
    """Select rows by a list of IDs, safely handling an empty list."""
    values = list(dict.fromkeys(value for value in values if value is not None))

    if not values:
        return []

    placeholders = ",".join("?" for _ in values)
    sql = f"SELECT * FROM {table} WHERE {column} IN ({placeholders})"

    if extra_sql:
        sql += f" AND ({extra_sql})"

    return fetch_all(
        database,
        sql,
        tuple(values) + tuple(extra_params),
    )


def retrieve_case_evidence(request):
    """
    Retrieve all relevant evidence for one marketing request.

    Scope-specific limits are never borrowed from other scopes.
    Reports published after the request's as_of date are excluded.
    Settlement dates are preserved for downstream status evaluation.
    """
    case_id = request["case_id"]
    campaign_id = request["campaign_id"]
    as_of = request["as_of"]

    # 1. Eligible and ineligible scopes are both retained for auditing.
    scopes = fetch_all(
        "case_scopes",
        """
        SELECT *
        FROM case_scopes
        WHERE case_id = ?
        ORDER BY scope_id
        """,
        (case_id,),
    )

    scope_ids = [scope["scope_id"] for scope in scopes]

    # 2. Retrieve every campaign ad, including peer ads assigned to the campaign.
    ads = fetch_all(
        "ads",
        """
        SELECT *
        FROM ads
        WHERE campaign_id = ?
        ORDER BY ad_id
        """,
        (campaign_id,),
    )

    ad_ids = [ad["ad_id"] for ad in ads]
    brand = next((ad.get("brand") for ad in ads if ad.get("ad_source") == "campaign"), None)
    brief_path = BRIEFS_DIR / f"{_slug(brand)}.md" if brand else None
    campaign_brief = brief_path.read_text(encoding="utf-8") if brief_path and brief_path.is_file() else None

    # 3. Historical deliveries are restricted to this request's scopes
    # and cannot come from after the evidence cutoff.
    deliveries = _select_by_ids(
        "delivery_report",
        "delivery_report",
        "scope_id",
        scope_ids,
        "delivery_date <= ?",
        (as_of,),
    )

    delivery_ids = [row["delivery_id"] for row in deliveries]

    # 4. Only reports published by the cutoff are considered available.
    # settles_on is deliberately not filtered: later settlement means
    # the report may still be pending at the decision cutoff.
    outcomes = _select_by_ids(
        "outcome_reports",
        "outcome_reports",
        "delivery_id",
        delivery_ids,
        "reported_on <= ?",
        (as_of,),
    )

    secondary = _select_by_ids(
        "secondary_reports",
        "secondary_reports",
        "delivery_id",
        delivery_ids,
        "reported_on <= ?",
        (as_of,),
    )

    # 5. Limits must match the exact request scopes and campaign ads.
    # Future-effective and post-cutoff records are excluded.
    limits_by_scope = _select_by_ids(
        "ad_limits",
        "ad_limits",
        "scope_id",
        scope_ids,
        "reported_on <= ?",
        (as_of,),
    )

    limits = [
        row for row in limits_by_scope
        if row["ad_id"] in set(ad_ids)
    ]

    # 6. Completed experiment evidence linked to retrieved deliveries.
    ab_tests = _select_by_ids(
        "ab_tests",
        "ab_tests",
        "delivery_id",
        delivery_ids,
        "reported_on <= ?",
        (as_of,),
    )

    # 7. Video segment evidence, also cutoff-aware.
    video_segments = _select_by_ids(
        "video_segment_metrics",
        "video_segment_metrics",
        "delivery_id",
        delivery_ids,
        "reported_on <= ?",
        (as_of,),
    )

    return {
        "case_id": case_id,
        "campaign_id": campaign_id,
        "as_of": as_of,
        "decision_deadline": request["decision_deadline"],
        "request": request,
        "campaign_brief": campaign_brief,
        "scopes": scopes,
        "ads": ads,
        "deliveries": deliveries,
        "outcomes": outcomes,
        "secondary_reports": secondary,
        "ad_limits": limits,
        "ab_tests": ab_tests,
        "video_segments": video_segments,
    }
