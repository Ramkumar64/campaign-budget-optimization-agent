"""Deterministic, evidence-constrained campaign allocation."""
import math
import re
from collections import defaultdict
from engine.metrics import compute_delivery_performance, select_outcome_report, select_secondary_report, secondary_rate_percent
from engine.eligibility import evaluate_case_eligibility


def _round(value):
    return round(float(value) + 1e-10, 2)


def _source_id(record, key):
    return record.get(key)


def _secondary_state(report, request):
    if report is None:
        return None, "unavailable", None
    rate = secondary_rate_percent(report)
    if rate is None:
        return None, "pending", None
    settles = report.get("settles_on")
    if settles and settles > request["as_of"]:
        return rate, "pending", None
    op, limit = request.get("secondary_operator"), request.get("secondary_limit_pct")
    meets = (rate <= limit) if op == "<=" else (rate >= limit) if op == ">=" else None
    return rate, "confirmed", meets


def _campaign_delivery_scope_ok(delivery, scope_by_id):
    scope = scope_by_id.get(delivery.get("scope_id"), {})
    return bool(scope.get("eligible") == 1)


def _finance_contribution(reason):
    match = re.search(r"contribution is \$([0-9]+(?:\.[0-9]+)?)", (reason or ""), re.I)
    return float(match.group(1)) if match else None


def _reservation_terms(item, request):
    constraint = item.get("funding_constraint") or {}
    finance = constraint.get("finance_terms") or []
    price = None
    contribution = None
    for row in finance:
        if row.get("reported_on", "") <= request["as_of"] and row.get("effective_on", "") <= request["decision_deadline"]:
            price = row.get("max_spend_usd")
            contribution = _finance_contribution(row.get("reason"))
    # Some signed per-ad contribution terms are stated in the request itself.
    question = request.get("question") or ""
    ad_id = item.get("ad_id")
    pattern = rf"\$([0-9]+(?:\.[0-9]+)?)\s+per qualifying (?:unit|order|outcome)[^.;]*?for\s+{re.escape(ad_id)}\b"
    match = re.search(pattern, question, re.I)
    if match:
        contribution = float(match.group(1))
        price = price or float(request["budget_usd"])
    if price is None and contribution is not None:
        price = float(request["budget_usd"])
    return price, contribution


def _eligible_candidates(request, evidence):
    perf = compute_delivery_performance(request, evidence)
    scopes = {s["scope_id"]: s for s in evidence.get("scopes", [])}
    elig = evaluate_case_eligibility(request, evidence)
    elig_by_key = {(x["scope_id"], x["ad_id"]): x for x in elig}
    by_ad_scope = defaultdict(list)
    for row in perf:
        by_ad_scope[(row["scope_id"], row["ad_id"])].append(row)
    outcomes = {
        (x["delivery_id"], x["event"]): x
        for x in select_outcome_report(evidence.get("outcomes", []), request["as_of"])
    }
    secondary = {
        (x["delivery_id"], x["metric"]): x
        for x in select_secondary_report(evidence.get("secondary_reports", []), request["as_of"])
    }
    candidates = []
    for key, item in elig_by_key.items():
        if not item["eligible"] or not item["fundable"]:
            continue
        scope = scopes.get(item["scope_id"], {})
        if scope.get("eligible") != 1:
            continue
        # A missing cap is not treated as unlimited authorization.
        cap = item.get("effective_max_spend_usd")
        if cap is None or cap <= 0:
            continue
        rows = by_ad_scope.get(key, [])
        if not rows:
            continue
        # Aggregate delivery evidence only within this exact ad/scope.
        measured = [r for r in rows if r.get("outcome_count") is not None and r.get("spend_usd") is not None]
        if not measured:
            continue
        total_spend = sum(r["spend_usd"] for r in measured)
        total_outcomes = sum(r["outcome_count"] for r in measured)
        if total_spend <= 0 or total_outcomes <= 0:
            continue
        secondary_for_deliveries = [
            secondary.get((row["delivery_id"], request["secondary_metric"]))
            for row in measured
        ]
        secondary_numerator = None
        secondary_denominator = None
        if not secondary_for_deliveries or any(x is None for x in secondary_for_deliveries):
            latest_secondary = None
            rate, sec_status, meets = None, "unavailable", None
        elif any(x.get("settles_on") and x["settles_on"] > request["as_of"] for x in secondary_for_deliveries):
            latest_secondary = max(secondary_for_deliveries, key=lambda x: x.get("reported_on") or "")
            rate, sec_status, meets = None, "pending", None
        else:
            numerator = sum(x.get("numerator") or 0 for x in secondary_for_deliveries)
            denominator = sum(x.get("denominator") or 0 for x in secondary_for_deliveries)
            secondary_numerator, secondary_denominator = numerator, denominator
            latest_secondary = max(secondary_for_deliveries, key=lambda x: x.get("reported_on") or "")
            rate = (numerator / denominator * 100.0) if denominator else None
            sec_status = "confirmed" if rate is not None else "unavailable"
            op, limit = request.get("secondary_operator"), request.get("secondary_limit_pct")
            meets = (rate <= limit) if rate is not None and op == "<=" else (rate >= limit) if rate is not None and op == ">=" else None
        # A known failure is disqualifying. Pending is not represented as a pass.
        if meets is False:
            continue
        if sec_status != "confirmed":
            continue
        deliveries = [r for r in measured]
        candidates.append({
            "scope_id": item["scope_id"], "ad_id": item["ad_id"],
            "cap": float(cap), "required": item.get("required_spend_usd"),
            "constraint_type": item.get("constraint_type"),
            "historical_spend": total_spend, "historical_outcomes": total_outcomes,
            "cpo": total_spend / total_outcomes,
            "secondary_rate": rate, "secondary_status": sec_status,
            "secondary_meets": meets, "secondary_report": latest_secondary,
            "secondary_numerator": secondary_numerator,
            "secondary_denominator": secondary_denominator,
            "deliveries": deliveries, "eligibility": item,
            "scope": scope,
        })
    return candidates


def _metrics_entry(request, candidate, allocation=None, primary_override=None):
    if primary_override is not None:
        primary = primary_override
    else:
        primary = {
            "name": "cost_per_outcome",
            "value": _round(candidate["cpo"]),
            "unit": "USD",
            "status": "confirmed",
        }
    secondary = {
        "name": request["secondary_metric"],
        "value": _round(candidate["secondary_rate"]),
        "unit": "percent", "status": candidate["secondary_status"],
        "operator": request["secondary_operator"],
        "limit": request["secondary_limit_pct"],
        "meets_limit": candidate["secondary_meets"],
        "observed_count": candidate.get("secondary_numerator"),
        "denominator": candidate.get("secondary_denominator"),
        "maximum_allowed_count": (
            math.floor(request["secondary_limit_pct"] * candidate["secondary_denominator"] / 100.0)
            if request.get("secondary_operator") == "<="
            and request.get("secondary_limit_pct") is not None
            and candidate.get("secondary_denominator") is not None
            else None
        ),
    }
    result = {
        "ad_variant_id": candidate["ad_id"],
        "scope": {"scope_id": candidate["scope_id"]},
        "spend_usd": _round(candidate["historical_spend"]),
        "qualifying_outcomes": candidate["historical_outcomes"],
        "primary": primary, "secondary": secondary,
    }
    if allocation is not None:
        result["recommended_allocation_usd"] = _round(allocation)
    return result


def _evidence_refs(request, evidence, candidates, comparisons):
    refs = [{"source_id": request["case_id"], "detail": f"Request objective, budget ${request['budget_usd']:.2f}, cutoff {request['as_of']} and deadline {request['decision_deadline']}."}]
    seen = {request["case_id"]}
    def add(source, detail):
        if source and source not in seen:
            seen.add(source); refs.append({"source_id": source, "detail": detail})
    for c in candidates:
        add(c["scope_id"], f"Targeting and eligibility for {c['scope_id']}.")
        for d in c["deliveries"]:
            add(d["delivery_id"], f"Historical delivery for {c['ad_id']} in {c['scope_id']}: spend and funnel context.")
            if d.get("outcome_report_id"):
                add(d["outcome_report_id"], f"Qualifying {request['success_event']} count for delivery {d['delivery_id']}.")
            if d.get("secondary_report_id"):
                add(d["secondary_report_id"], f"{request['secondary_metric']} measurement for delivery {d['delivery_id']}.")
        for limit in c["eligibility"].get("applicable_limits", []):
            add(limit.get("limit_id"), limit.get("reason", "Applicable ad funding constraint."))
    for comp in comparisons:
        add(comp.get("comparison_id"), comp.get("finding", "Completed comparison evidence."))
    return refs


def _objective_cost(request, candidates):
    budget = float(request["budget_usd"])
    chosen = []
    remaining = budget
    scope_remaining = {}
    for c in candidates:
        cap = c["scope"].get("max_spend_usd")
        scope_remaining[c["scope_id"]] = float(cap) if cap is not None else budget
    # Rank only confirmed secondary-pass candidates by observed CPO.
    for c in sorted(candidates, key=lambda x: (x["cpo"], -x["historical_outcomes"], x["ad_id"], x["scope_id"])):
        if remaining <= 0:
            break
        local_room = scope_remaining.get(c["scope_id"], 0.0)
        amount = min(remaining, c["cap"], local_room)
        if c["required"] is not None:
            amount = c["required"] if c["required"] <= remaining and c["required"] <= c["cap"] and c["required"] <= local_room else 0
        if amount <= 0:
            continue
        chosen.append((c, amount))
        remaining -= amount
        scope_remaining[c["scope_id"]] = max(0.0, local_room - amount)
    return chosen, max(0.0, remaining)


def _objective_max_outcomes(request, candidates):
    budget = float(request["budget_usd"])
    options = []
    for c in candidates:
        price = c["required"]
        if price is None or price <= 0 or price > budget or price > c["cap"]:
            continue
        projected = math.floor((price / c["historical_spend"]) * c["historical_outcomes"])
        options.append((projected, c, price))
    if options:
        _, best, price = max(options, key=lambda x: (x[0], -x[2], x[1]["ad_id"]))
        return [(best, price)], budget-price

    # Flexible placements: maximize projected confirmed outcomes within each
    # ad cap, aggregate scope cap, and the request's total budget.
    chosen = []
    remaining = budget
    scope_remaining = {}
    for c in candidates:
        cap = c["scope"].get("max_spend_usd")
        scope_remaining[c["scope_id"]] = float(cap) if cap is not None else budget
    for c in sorted(candidates, key=lambda x: (-x["historical_outcomes"] / x["historical_spend"], x["ad_id"], x["scope_id"])):
        local_room = scope_remaining.get(c["scope_id"], 0.0)
        amount = min(remaining, c["cap"], local_room)
        if amount > 0:
            chosen.append((c, amount))
            remaining -= amount
            scope_remaining[c["scope_id"]] = max(0.0, local_room - amount)
        if remaining <= 0:
            break
    return chosen, max(0.0, remaining)


def _objective_net_value(request, candidates):
    budget = float(request["budget_usd"])
    incentive = float(request.get("incentive_cost_usd") or 0)
    options = []
    # Reservation cases require one complete booking and use signed terms.
    for c in candidates:
        price, contribution = _reservation_terms(c["eligibility"], request)
        if price is None or contribution is None or price <= 0 or price > budget or price > c["cap"]:
            continue
        projected = math.floor((price / c["historical_spend"]) * c["historical_outcomes"])
        net = (contribution - incentive) * projected - price
        options.append((net, c, price, projected, contribution))
    if options:
        net, best, price, projected, contribution = max(options, key=lambda x: (x[0], x[3], x[1]["ad_id"]))
        if net <= 0:
            return [], budget, [{"status":"rejected","reason":"No signed reservation has positive projected net value."}]
        details = [{"status":"selected","ad_variant_id":best["ad_id"],"scope":{"scope_id":best["scope_id"]},"reservation_usd":_round(price),"projected_outcomes":projected,"contribution_per_outcome_usd":_round(contribution),"projected_net_value_usd":_round(net)}]
        return [(best, price)], budget-price, details

    # Non-reservation net-contribution requests provide contribution per outcome.
    contribution = request.get("outcome_value_usd")
    if contribution is None:
        return [], budget, [{"status":"unresolved","reason":"No signed contribution or per-outcome value is available; spending is left unallocated."}]
    ranked = []
    for c in candidates:
        net_per_outcome = float(contribution) - incentive - c["cpo"]
        if net_per_outcome > 0:
            ranked.append((net_per_outcome, c))
    chosen = []
    remaining = budget
    scope_remaining = {}
    for _, c in ranked:
        cap = c["scope"].get("max_spend_usd")
        scope_remaining[c["scope_id"]] = float(cap) if cap is not None else budget
    for net_per_outcome, c in sorted(ranked, key=lambda x: (-x[0], x[1]["cpo"], x[1]["ad_id"], x[1]["scope_id"])):
        local_room = scope_remaining.get(c["scope_id"], 0.0)
        amount = min(remaining, c["cap"], local_room)
        if c["required"] is not None:
            amount = c["required"] if c["required"] <= remaining and c["required"] <= c["cap"] and c["required"] <= local_room else 0
        if amount > 0:
            chosen.append((c, amount))
            remaining -= amount
            scope_remaining[c["scope_id"]] = max(0.0, local_room - amount)
        if remaining <= 0:
            break
    return chosen, max(0.0, remaining), []


def build_decision(request, evidence, comparisons=None):
    comparisons = comparisons or []
    candidates = _eligible_candidates(request, evidence)
    objective = request["objective"]
    extra = []
    if objective == "cost_per_outcome":
        chosen, unallocated = _objective_cost(request, candidates)
    elif objective == "max_confirmed_outcomes":
        chosen, unallocated = _objective_max_outcomes(request, candidates)
    elif objective == "net_value":
        chosen, unallocated, extra = _objective_net_value(request, candidates)
    else:
        chosen, unallocated = [], float(request["budget_usd"])
    allocations = [{
        "ad_variant_id": c["ad_id"],
        "scope": {"scope_id": c["scope_id"]},
        "allocation_usd": _round(amount),
    } for c, amount in chosen]
    decision_metrics = []
    for c, amount in chosen:
        projected = math.floor((amount / c["historical_spend"]) * c["historical_outcomes"])
        if objective == "max_confirmed_outcomes":
            primary = {"name": "projected_confirmed_outcomes", "value": projected, "unit": "outcomes", "status": "projected"}
        elif objective == "net_value":
            price, contribution = _reservation_terms(c["eligibility"], request)
            if contribution is None:
                contribution = request.get("outcome_value_usd")
            if contribution is not None:
                incentive = float(request.get("incentive_cost_usd") or 0)
                net = (float(contribution) - incentive) * projected - amount
                primary = {"name": "projected_net_value", "value": _round(net), "unit": "USD", "status": "projected"}
            else:
                primary = {"name": "net_value", "value": None, "unit": "USD", "status": "unavailable"}
        else:
            primary = {"name": "cost_per_outcome", "value": _round(c["cpo"]), "unit": "USD", "status": "confirmed"}
        decision_metrics.append(_metrics_entry(request, c, amount, primary))
    # Include candidate metric rows that materially explain an unallocated decision.
    if not decision_metrics:
        decision_metrics = [_metrics_entry(request, c) for c in candidates[:8]]
    if extra:
        decision_metrics.extend(extra)
    refs = _evidence_refs(request, evidence, candidates, comparisons)
    rationale = (
        f"Objective: {objective}. Funded {len(allocations)} placement(s) using only campaign-owned ads in eligible scopes with a resolved positive spend cap and a confirmed secondary-metric pass. "
        f"Allocated ${sum(x['allocation_usd'] for x in allocations):.2f} of ${float(request['budget_usd']):.2f}; "
        f"${unallocated:.2f} remains unallocated where eligible evidence or approved capacity did not support additional spend. "
        "Historical performance is an observed reference, not a guaranteed forecast."
    )
    return {
        "case_id": request["case_id"],
        "allocations": allocations,
        "unallocated": _round(unallocated),
        "decision_metrics": decision_metrics,
        "creative_recommendations": [],
        "comparisons": comparisons,
        "evidence_refs": refs,
        "rationale": rationale,
        "candidate_count": len(candidates),
    }
