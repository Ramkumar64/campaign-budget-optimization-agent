"""Deterministic checks for the full scored output."""
import csv
import json
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_DIR))
PROJECT_ROOT = CODE_DIR.parent
from data.loader import load_requests
from data.retrieval import retrieve_case_evidence
from engine.eligibility import evaluate_case_eligibility

FIELDS = ["case_id", "allocations_json", "unallocated_budget_usd",
          "decision_metrics_json", "creative_recommendations_json",
          "comparisons_json", "evidence_refs_json", "rationale"]


def evaluate(output_path=None):
    output_path = Path(output_path) if output_path else PROJECT_ROOT / "output.csv"
    requests = load_requests()
    with output_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        header = reader.fieldnames
    by_case = {r["case_id"]: r for r in rows}
    verdicts = []
    for request in requests:
        case_id = request["case_id"]
        errors = []
        row = by_case.get(case_id)
        if row is None:
            verdicts.append((case_id, "FAIL", ["missing output row"], {}))
            continue
        try:
            allocations = json.loads(row["allocations_json"])
            metrics = json.loads(row["decision_metrics_json"])
            creative = json.loads(row["creative_recommendations_json"])
            comparisons = json.loads(row["comparisons_json"])
            refs = json.loads(row["evidence_refs_json"])
            if not all(isinstance(x, list) for x in (allocations, metrics, creative, comparisons, refs)):
                errors.append("JSON columns must contain arrays")
        except Exception as exc:
            verdicts.append((case_id, "FAIL", [f"invalid JSON: {exc}"], {}))
            continue
        budget = float(request["budget_usd"])
        allocated = sum(float(a.get("allocation_usd", 0)) for a in allocations)
        unallocated = float(row["unallocated_budget_usd"])
        if allocated < -0.001 or unallocated < -0.001 or abs(allocated + unallocated - budget) > 0.02:
            errors.append("budget does not reconcile")
        if header != FIELDS:
            errors.append("header mismatch")
        if not row["rationale"].strip():
            errors.append("missing rationale")
        if not refs or any(not x.get("source_id") or not x.get("detail") for x in refs):
            errors.append("missing or malformed evidence references")

        evidence = retrieve_case_evidence(request)
        eligibility = evaluate_case_eligibility(request, evidence)
        elig = {(x["scope_id"], x["ad_id"]): x for x in eligibility}
        scope_caps = {s["scope_id"]: s.get("max_spend_usd") for s in evidence.get("scopes", [])}
        scope_totals = {}
        metric_by_key = {
            (x.get("scope", {}).get("scope_id"), x.get("ad_variant_id")): x
            for x in metrics if isinstance(x, dict) and x.get("ad_variant_id") and isinstance(x.get("secondary"), dict)
        }
        for allocation in allocations:
            scope_id = allocation.get("scope", {}).get("scope_id")
            ad_id = allocation.get("ad_variant_id")
            amount = float(allocation.get("allocation_usd", 0))
            scope_totals[scope_id] = scope_totals.get(scope_id, 0.0) + amount
            item = elig.get((scope_id, ad_id))
            if not item or not item["eligible"] or not item["fundable"]:
                errors.append(f"ineligible or unfundable allocation {(scope_id, ad_id)}")
            elif item.get("effective_max_spend_usd") is None or amount > item["effective_max_spend_usd"] + 0.01:
                errors.append(f"allocation exceeds ad/scope cap {(scope_id, ad_id)}")
            metric = metric_by_key.get((scope_id, ad_id))
            if metric is None:
                errors.append(f"missing decision metrics for {(scope_id, ad_id)}")
            elif metric.get("secondary", {}).get("meets_limit") is not True:
                errors.append(f"secondary limit not confirmed as passing for {(scope_id, ad_id)}")
        for scope_id, total in scope_totals.items():
            cap = scope_caps.get(scope_id)
            if cap is not None and total > cap + 0.01:
                errors.append(f"aggregate scope cap exceeded for {scope_id}")

        detail = {
            "objective": request["objective"],
            "allocated": round(allocated, 2),
            "unallocated": round(unallocated, 2),
            "placements": len(allocations),
            "retrieved": {
                "scopes": len(evidence["scopes"]), "ads": len(evidence["ads"]),
                "deliveries": len(evidence["deliveries"]), "outcome_reports": len(evidence["outcomes"]),
                "secondary_reports": len(evidence["secondary_reports"]),
                "ad_limits": len(evidence["ad_limits"]), "ab_tests": len(evidence["ab_tests"]),
                "video_segments": len(evidence["video_segments"]),
            },
            "completed_comparisons": len(comparisons),
            "creative_recommendations": len(creative),
            "evidence_refs": len(refs),
        }
        verdicts.append((case_id, "PASS" if not errors else "FAIL", errors, detail))
    if len(rows) != len(requests):
        verdicts.append(("RUN_COVERAGE", "FAIL", [f"expected {len(requests)} rows, got {len(rows)}"], {}))
    return verdicts


def main():
    verdicts = evaluate()
    out = PROJECT_ROOT / "code" / "evaluation" / "evaluation.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    passed = sum(v[1] == "PASS" for v in verdicts)
    with out.open("w", encoding="utf-8", newline="\n") as f:
        f.write("# Full scored-run evaluation\n\n")
        f.write(f"Deterministic structural and policy checks: **{passed}/{len(verdicts)} passed**.\n\n")
        f.write("Checks cover exact scored-case coverage, JSON-array shape, budget reconciliation, evidence-reference shape, request-scoped eligibility, resolved ad and aggregate scope caps, and a confirmed passing secondary limit for every funded placement. Retrieval counts and decision summaries are included per case. These checks do not prove causal effects or guarantee future performance.\n\n")
        f.write("| Case | Verdict | Objective | Allocated | Unallocated | Placements | Retrieved evidence (scopes / ads / deliveries / outcomes / secondary / limits / tests / video) | Comparisons | Creative | Refs | Findings |\n")
        f.write("|---|---|---:|---:|---:|---:|---|---:|---:|---:|---|\n")
        for case_id, verdict, errors, detail in verdicts:
            ev = detail.get("retrieved", {})
            counts = " / ".join(str(ev.get(k, 0)) for k in ("scopes","ads","deliveries","outcome_reports","secondary_reports","ad_limits","ab_tests","video_segments"))
            findings = "; ".join(errors) if errors else "No structural or allocation-policy violations detected"
            f.write(f"| {case_id} | {verdict} | {detail.get('objective','-')} | {detail.get('allocated','-')} | {detail.get('unallocated','-')} | {detail.get('placements','-')} | {counts or '-'} | {detail.get('completed_comparisons','-')} | {detail.get('creative_recommendations','-')} | {detail.get('evidence_refs','-')} | {findings} |\n")
    print(f"{passed}/{len(verdicts)} passed; report: {out}")
    return 0 if passed == len(verdicts) else 1


if __name__ == "__main__":
    raise SystemExit(main())
