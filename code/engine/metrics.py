"""As-of-aware selection of authoritative marketing measurement reports."""

from collections import defaultdict


def _reported_by_as_of(report, as_of):
    """Return whether a report was published by the request cutoff."""
    reported_on = report.get("reported_on")
    return bool(reported_on and reported_on <= as_of)


def _latest(reports):
    """Return the latest report, with report ID as a deterministic tie-breaker."""
    return max(
        reports,
        key=lambda report: (
            report.get("reported_on") or "",
            report.get("report_id") or "",
        ),
        default=None,
    )


def select_outcome_report(reports, as_of):
    """
    Select one report per (delivery_id, event).

    Priority:
    1. Final unique qualifying outcomes after reconciliation.
    2. Signed review replacing a cumulative snapshot.
    3. Signed reconciliation.
    4. A newer pending qualification review, if it supersedes an older value.
    5. Latest remaining non-dashboard report.

    Operational dashboard exports are excluded because they may include
    duplicate submissions or pending checks.
    """
    groups = defaultdict(list)

    for report in reports:
        if not _reported_by_as_of(report, as_of):
            continue

        definition = (report.get("measurement_definition") or "").lower()

        if "operational dashboard export" in definition:
            continue

        key = (report.get("delivery_id"), report.get("event"))
        groups[key].append(report)

    selected = []

    for group_reports in groups.values():
        final_reports = [
            report for report in group_reports
            if "final unique qualifying outcomes after reconciliation"
            in (report.get("measurement_definition") or "").lower()
        ]

        replacement_reports = [
            report for report in group_reports
            if "signed review replacing the cumulative snapshot"
            in (report.get("measurement_definition") or "").lower()
        ]

        signed_reconciliations = [
            report for report in group_reports
            if "signed" in (report.get("measurement_definition") or "").lower()
            and "reconciliation" in (
                report.get("measurement_definition") or ""
            ).lower()
            and report not in replacement_reports
        ]

        if final_reports:
            chosen = _latest(final_reports)
        elif replacement_reports:
            chosen = _latest(replacement_reports)
        elif signed_reconciliations:
            chosen = _latest(signed_reconciliations)
        else:
            pending_reports = [
                report for report in group_reports
                if report.get("count") is None
                and "qualification review still open"
                in (report.get("measurement_definition") or "").lower()
            ]
            measured_reports = [
                report for report in group_reports
                if report.get("count") is not None
            ]

            latest_pending = _latest(pending_reports)
            latest_measured = _latest(measured_reports)

            if (
                latest_pending
                and (
                    latest_measured is None
                    or latest_pending.get("reported_on", "")
                    >= latest_measured.get("reported_on", "")
                )
            ):
                chosen = latest_pending
            else:
                chosen = latest_measured or _latest(group_reports)

        if chosen is not None:
            selected.append(chosen)

    return selected


def select_secondary_report(reports, as_of):
    """
    Select the latest published report per (delivery_id, metric).

    A latest NULL numerator remains pending; it is never converted to zero
    or replaced by an older measurement.
    """
    groups = defaultdict(list)

    for report in reports:
        if _reported_by_as_of(report, as_of):
            key = (report.get("delivery_id"), report.get("metric"))
            groups[key].append(report)

    return [
        _latest(group_reports)
        for group_reports in groups.values()
    ]


def secondary_rate_percent(report):
    """Calculate a secondary metric percentage, preserving pending values."""
    if report is None:
        return None

    numerator = report.get("numerator")
    denominator = report.get("denominator")

    if numerator is None or denominator in (None, 0):
        return None

    return (numerator / denominator) * 100.0


def _safe_divide(numerator, denominator):
    """Divide only when both values are available and the denominator is nonzero."""
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator


def secondary_limit_status(rate_percent, operator, limit_percent):
    """Evaluate a measured secondary rate against the request's limit."""
    if rate_percent is None or limit_percent is None:
        return "pending"

    if operator == "<=":
        return "pass" if rate_percent <= limit_percent else "fail"

    if operator == ">=":
        return "pass" if rate_percent >= limit_percent else "fail"

    raise ValueError(f"Unsupported secondary operator: {operator}")


def compute_delivery_performance(request, evidence):
    """
    Calculate historical performance for each retrieved delivery.

    Only the request's success event is used for the outcome count.
    These are observed historical metrics, not forecasts.
    """
    outcomes = select_outcome_report(
        evidence.get("outcomes", []),
        request["as_of"],
    )

    secondary_reports = select_secondary_report(
        evidence.get("secondary_reports", []),
        request["as_of"],
    )

    ads_by_id = {
        ad["ad_id"]: ad
        for ad in evidence.get("ads", [])
    }

    outcomes_by_delivery = {
        report["delivery_id"]: report
        for report in outcomes
        if report.get("event") == request["success_event"]
    }

    secondary_by_delivery = {
        report["delivery_id"]: report
        for report in secondary_reports
        if report.get("metric") == request["secondary_metric"]
    }

    performance = []

    for delivery in evidence.get("deliveries", []):
        delivery_id = delivery["delivery_id"]
        ad_id = delivery.get("ad_id")
        ad = ads_by_id.get(ad_id, {})
        outcome = outcomes_by_delivery.get(delivery_id)
        secondary = secondary_by_delivery.get(delivery_id)

        spend = delivery.get("spend_usd")
        outcome_count = outcome.get("count") if outcome else None
        if outcome and outcome.get("settles_on") and outcome["settles_on"] > request["as_of"]:
            outcome_count = None
        secondary_rate = secondary_rate_percent(secondary)

        ctr = _safe_divide(
            delivery.get("clicks"),
            delivery.get("impressions"),
        )
        cpm = _safe_divide(
            spend,
            delivery.get("impressions"),
        )

        performance.append({
            "delivery_id": delivery_id,
            "scope_id": delivery.get("scope_id"),
            "ad_id": ad_id,
            "ad_source": ad.get("ad_source"),
            "delivery_date": delivery.get("delivery_date"),
            "spend_usd": spend,
            "impressions": delivery.get("impressions"),
            "clicks": delivery.get("clicks"),
            "interactions": delivery.get("interactions"),
            "outcome_event": request["success_event"],
            "outcome_count": outcome_count,
            "cost_per_outcome_usd": _safe_divide(
                spend, outcome_count
            ),
            "click_through_rate_pct": (
                ctr * 100 if ctr is not None else None
            ),
            "cpm_usd": (
                cpm * 1000 if cpm is not None else None
            ),
            "secondary_metric": request["secondary_metric"],
            "secondary_rate_pct": secondary_rate,
            "secondary_limit_status": secondary_limit_status(
                secondary_rate,
                request["secondary_operator"],
                request["secondary_limit_pct"],
            ),
            "outcome_report_id": (
                outcome.get("report_id") if outcome else None
            ),
            "secondary_report_id": (
                secondary.get("report_id") if secondary else None
            ),
        })

    return performance
