"""Completed A/B comparison reconstruction from assigned delivery records."""
from collections import defaultdict
import re
from engine.metrics import compute_delivery_performance, select_secondary_report


def analyze_comparisons(request, evidence):
    performance = compute_delivery_performance(request, evidence)
    perf_by_delivery = {x["delivery_id"]: x for x in performance}
    ads = {x["ad_id"]: x for x in evidence.get("ads", [])}
    grouped = defaultdict(lambda: defaultdict(list))
    for row in evidence.get("ab_tests", []):
        if row.get("reported_on", "") <= request["as_of"]:
            grouped[row["comparison_id"]][row["arm_id"]].append(row)
    results = []
    for comparison_id, arms in grouped.items():
        arm_summaries = []
        total = []
        selected_secondary = select_secondary_report(
            evidence.get("secondary_reports", []), request["as_of"]
        )
        secondary_by_delivery = {
            x["delivery_id"]: x for x in selected_secondary
            if x.get("metric") == request["secondary_metric"]
        }
        for arm_id, assignments in arms.items():
            rows = [perf_by_delivery[x["delivery_id"]] for x in assignments if x["delivery_id"] in perf_by_delivery]
            if not rows:
                continue
            spend = sum(x.get("spend_usd") or 0 for x in rows)
            outcomes = [x.get("outcome_count") for x in rows]
            known = [x for x in outcomes if x is not None]
            outcome_total = sum(known) if len(known) == len(outcomes) else None
            cpo = spend / outcome_total if outcome_total else None

            secondary_reports = [secondary_by_delivery.get(x["delivery_id"]) for x in rows]
            secondary_rate = None
            secondary_status = "unavailable"
            secondary_meets = None
            if secondary_reports and all(secondary_reports):
                if any(x.get("settles_on") and x["settles_on"] > request["as_of"] for x in secondary_reports):
                    secondary_status = "pending"
                else:
                    numer = sum(x.get("numerator") or 0 for x in secondary_reports)
                    denom = sum(x.get("denominator") or 0 for x in secondary_reports)
                    if denom:
                        secondary_rate = numer / denom * 100
                        secondary_status = "confirmed"
                        limit = request.get("secondary_limit_pct")
                        operator = request.get("secondary_operator")
                        secondary_meets = (
                            secondary_rate <= limit if operator == "<="
                            else secondary_rate >= limit if operator == ">="
                            else None
                        )
            arm_summaries.append({
                "arm_id": arm_id, "delivery_ids": [x["delivery_id"] for x in rows],
                "ads": sorted({x["ad_id"] for x in rows}),
                "spend_usd": round(spend, 2), "qualifying_outcomes": outcome_total,
                "outcomes_status": "confirmed" if outcome_total is not None else "pending",
                "cost_per_outcome_usd": round(cpo, 2) if cpo is not None else None,
                "secondary_metric": request["secondary_metric"],
                "secondary_rate_pct": round(secondary_rate, 2) if secondary_rate is not None else None,
                "secondary_status": secondary_status,
                "secondary_operator": request["secondary_operator"],
                "secondary_limit_pct": request["secondary_limit_pct"],
                "secondary_meets_limit": secondary_meets,
            })
            total.extend(assignments)
        if len(arm_summaries) < 2:
            continue
        first = arm_summaries[0]
        second = arm_summaries[1]
        varied = sorted({
            match.group(1).strip()
            for x in total
            if (match := re.search(r"Added (.+?)(?:\.|$)", x.get("changed_element", ""), re.I))
        })
        held_text = next((x.get("held_fixed", "") for x in total if x.get("held_fixed")), "")
        held_match = re.search(r"Both arms shared (.+?)\. The ", held_text, re.I)
        held = [held_match.group(1)] if held_match else ([held_text] if held_text else [])
        finding = f"Compared {first['arm_id']} ({', '.join(first['ads'])}) with {second['arm_id']} ({', '.join(second['ads'])})."
        for arm in arm_summaries:
            limit_result = (
                "passes secondary limit" if arm["secondary_meets_limit"] is True
                else "fails secondary limit" if arm["secondary_meets_limit"] is False
                else f"secondary result {arm['secondary_status']}"
            )
            finding += f" {arm['arm_id']}: spend ${arm['spend_usd']:.2f}, qualifying outcomes {arm['qualifying_outcomes']} ({arm['outcomes_status']}), cost/outcome {arm['cost_per_outcome_usd']}, secondary rate {arm['secondary_rate_pct']}% ({limit_result})."
        results.append({
            "status": "analyzed", "comparison_id": comparison_id,
            "arms": [x["arm_id"] for x in arm_summaries], "arm_results": arm_summaries, "varied": varied, "held_fixed": held,
            "finding": finding,
        })
    return results
