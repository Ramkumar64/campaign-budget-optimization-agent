
"""Classify and resolve ad-limit evidence for a campaign decision."""

from collections import defaultdict
from datetime import date


def _date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def classify_limit_record(record):
    reason = (record.get("reason") or "").lower()

    if "signed indivisible booking" in reason:
        return "indivisible_booking"
    if "signed account finance terms" in reason:
        return "reservation_finance_terms"
    if "next-cycle finance revision" in reason:
        return "future_finance_revision"
    if "next release" in reason or "next allocation window" in reason:
        return "future_release"
    if "updated operations approval" in reason:
        return "operational_approval"
    if "provisional" in reason or "preliminary" in reason or "earlier" in reason:
        return "provisional_or_superseded"
    if "signed trafficking handoff" in reason or "signed placement clearance" in reason:
        return "signed_creative_or_placement"
    if "additional spend" in reason or "additional capacity" in reason:
        return "additional_capacity"

    return "ordinary_or_other_placement"


def _sort_key(record):
    return (
        record.get("effective_on") or "",
        record.get("reported_on") or "",
        record.get("limit_id") or "",
    )


def resolve_limit_records(
    records,
    as_of,
    decision_deadline,
    scope_id=None,
    ad_id=None,
):
    """
    Resolve dated limit evidence for one decision window.

    Returns records grouped by scope/ad and category. It does not
    interpret reservation prices as flexible caps or infer capacity
    from records that do not state it.
    """
    cutoff = _date(as_of)
    deadline = _date(decision_deadline)

    if cutoff is None or deadline is None:
        raise ValueError("Valid as_of and decision_deadline dates are required.")

    grouped = defaultdict(list)
    all_applicable = []

    for record in records:
        if scope_id is not None and record.get("scope_id") != scope_id:
            continue
        if ad_id is not None and record.get("ad_id") != ad_id:
            continue

        reported = _date(record.get("reported_on"))
        effective = _date(record.get("effective_on"))

        if reported is None or effective is None:
            continue
        if reported > cutoff or effective > deadline:
            continue

        item = dict(record)
        item["limit_category"] = classify_limit_record(record)

        key = (item.get("scope_id"), item.get("ad_id"))
        grouped[key].append(item)
        all_applicable.append(item)

    resolved = {}

    for key, history in grouped.items():
        history.sort(key=_sort_key)

        operational = [
            row for row in history
            if row["limit_category"] == "operational_approval"
        ]

        # The latest operational approval is the controlling stock/
        # capacity state when one is available.
        latest_operational = max(operational, key=_sort_key, default=None)

        reservations = [
            row for row in history
            if row["limit_category"] == "indivisible_booking"
        ]

        finance_terms = [
            row for row in history
            if row["limit_category"] == "reservation_finance_terms"
        ]

        provisional = [
            row for row in history
            if row["limit_category"] == "provisional_or_superseded"
        ]

        # Do not let a provisional quote become the current approval.
        ordinary_approvals = [
            row for row in history
            if row["limit_category"] in {
                "ordinary_or_other_placement",
                "signed_creative_or_placement",
                "additional_capacity",
            }
        ]

        resolved[key] = {
            "history": history,
            "latest_operational": latest_operational,
            "reservations": reservations,
            "finance_terms": finance_terms,
            "provisional_records": provisional,
            "ordinary_approvals": ordinary_approvals,
        }

    return {
        "applicable_records": sorted(all_applicable, key=_sort_key),
        "by_scope_ad": resolved,
        "count": len(all_applicable),
    }

def build_funding_constraint(state):
    """
    Convert a resolved scope/ad history into a funding constraint.

    Operational approvals can authorize positive spend as well as block it.
    Reservation prices remain all-or-nothing and finance terms remain
    attached to their specific reservations.
    """
    operational = state["latest_operational"]
    reservations = state["reservations"]
    approvals = list(state["ordinary_approvals"])

    result = {
        "funding_status": "review_required",
        "constraint_type": "unresolved",
        "max_spend_usd": None,
        "required_spend_usd": None,
        "remaining_capacity": None,
        "reservation_limit_id": None,
        "finance_terms": state["finance_terms"],
        "evidence_limit_ids": [
            row.get("limit_id")
            for row in state["history"]
            if row.get("limit_id")
        ],
        "reasons": [],
    }

    # A zero or exhausted operational approval blocks additional delivery.
    if operational is not None:
        capacity = operational.get("remaining_capacity")
        spend_cap = operational.get("max_spend_usd")

        result["remaining_capacity"] = capacity

        if (
            (capacity is not None and capacity <= 0)
            or (spend_cap is not None and spend_cap <= 0)
        ):
            result["funding_status"] = "blocked"
            result["constraint_type"] = "operational_block"
            result["max_spend_usd"] = 0.0
            result["reasons"].append(
                "Latest operational approval blocks additional delivery."
            )
            return result

    # A signed indivisible booking takes precedence over ordinary approvals.
    if reservations:
        latest = max(reservations, key=_sort_key)
        price = latest.get("max_spend_usd")

        result["funding_status"] = (
            "fundable" if price is not None and price > 0 else "review_required"
        )
        result["constraint_type"] = "indivisible_reservation"
        result["max_spend_usd"] = price
        result["required_spend_usd"] = price
        result["reservation_limit_id"] = latest.get("limit_id")
        result["reasons"].append(
            "Signed booking requires the full quoted amount; partial spend is not allowed."
        )
        return result

    # Finance terms alone do not authorize ordinary spend.
    if state["finance_terms"]:
        result["constraint_type"] = "reservation_finance_only"
        result["reasons"].append(
            "Finance terms are valid only for their specified full reservation."
        )
        return result

    # A positive operational approval is also a valid placement approval.
    if operational is not None:
        approvals.append(operational)

    if not approvals:
        result["reasons"].append(
            "No current positive spend approval was resolved."
        )
        return result

    latest_approval = max(approvals, key=_sort_key)
    spend_cap = latest_approval.get("max_spend_usd")

    result["constraint_type"] = "approved_placement_cap"
    result["max_spend_usd"] = spend_cap
    result["remaining_capacity"] = latest_approval.get("remaining_capacity")
    result["funding_status"] = (
        "fundable" if spend_cap is not None and spend_cap > 0 else "review_required"
    )
    result["reasons"].append(
        "Funding is limited by the latest applicable placement approval."
    )

    return result