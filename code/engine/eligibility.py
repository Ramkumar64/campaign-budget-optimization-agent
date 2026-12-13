
"""Scope, ad, and operational eligibility checks."""

import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from engine.limits import (
    resolve_limit_records,
    build_funding_constraint,
)


def _is_true(value):
    return value is True or value == 1 or value == "1"


def _minimum_cap(*values):
    """Return the tightest available non-negative spend cap."""
    caps = []

    for value in values:
        if value is None:
            continue

        cap = float(value)

        if cap < 0:
            return 0.0

        caps.append(cap)

    return min(caps) if caps else None


def evaluate_ad_scope(request, evidence, scope, ad):
    """
    Evaluate one ad in one scope.

    Eligibility describes targeting and campaign compatibility.
    Funding is evaluated separately using the central limit resolver.
    """
    eligibility_reasons = []
    funding_reasons = []

    scope_eligible = _is_true(scope.get("eligible"))
    campaign_matches = (
        ad.get("campaign_id") == request.get("campaign_id")
    )
    campaign_owned = ad.get("ad_source") == "campaign"

    if not scope_eligible:
        eligibility_reasons.append("Scope is marked ineligible.")

    if not campaign_matches:
        eligibility_reasons.append(
            "Ad does not belong to the requested campaign."
        )

    if ad.get("ad_source") == "peer":
        funding_reasons.append(
            "Peer ad: benchmark only; campaign budget cannot fund it."
        )
    elif not campaign_owned:
        funding_reasons.append(
            "Unknown ad source: funding is not permitted."
        )

    # Resolve dated ad-level limits using the central resolver.
    resolved = resolve_limit_records(
        evidence.get("ad_limits", []),
        request["as_of"],
        request["decision_deadline"],
        scope_id=scope.get("scope_id"),
        ad_id=ad.get("ad_id"),
    )

    state = resolved["by_scope_ad"].get(
        (scope.get("scope_id"), ad.get("ad_id"))
    )

    funding_constraint = (
        build_funding_constraint(state)
        if state is not None
        else None
    )

    scope_cap = scope.get("max_spend_usd")

    ad_cap = (
        funding_constraint.get("max_spend_usd")
        if funding_constraint is not None
        else None
    )

    funding_status = (
        funding_constraint["funding_status"]
        if funding_constraint is not None
        else "scope_limited"
    )

    constraint_type = (
        funding_constraint["constraint_type"]
        if funding_constraint is not None
        else "scope_limit_only"
    )

    required_spend = (
        funding_constraint.get("required_spend_usd")
        if funding_constraint is not None
        else None
    )

    # An indivisible reservation cannot exceed the scope ceiling.
    if required_spend is not None and scope_cap is not None:
        if required_spend > scope_cap:
            funding_status = "blocked"
            funding_reasons.append(
                "The full reservation price exceeds the scope spend ceiling."
            )

    # Calculate the effective cap only after all blocking checks.
    effective_cap = (
        0.0
        if funding_status == "blocked"
        else _minimum_cap(scope_cap, ad_cap)
    )

    if funding_constraint is not None:
        funding_reasons.extend(funding_constraint["reasons"])

        if funding_status == "blocked":
            funding_reasons.append(
                "The resolved funding constraints block this allocation."
            )

        if funding_status == "review_required":
            funding_reasons.append(
                "Specialized allocation review is required before funding."
            )

    eligible = not eligibility_reasons

    # Finance-only reservations are evaluated by the net-value allocator.
    fundable = (
        eligible
        and campaign_matches
        and campaign_owned
        and funding_status != "blocked"
        and not (
            funding_constraint is not None
            and funding_status == "review_required"
            and constraint_type != "reservation_finance_only"
        )
    )

    return {
        "case_id": request.get("case_id"),
        "scope_id": scope.get("scope_id"),
        "ad_id": ad.get("ad_id"),
        "eligible": eligible,
        "reasons": eligibility_reasons,
        "scope_max_spend_usd": scope_cap,
        "ad_max_spend_usd": ad_cap,
        "effective_max_spend_usd": effective_cap,
        "required_spend_usd": required_spend,
        "funding_constraint": funding_constraint,
        "funding_status": funding_status,
        "constraint_type": constraint_type,
        "applicable_limits": (
            state["history"] if state is not None else []
        ),
        "fundable": fundable,
        "funding_reasons": funding_reasons,
    }


def evaluate_case_eligibility(request, evidence):
    """Evaluate every campaign ad against every request scope."""
    results = []

    for scope in evidence.get("scopes", []):
        for ad in evidence.get("ads", []):
            results.append(
                evaluate_ad_scope(request, evidence, scope, ad)
            )

    return results
