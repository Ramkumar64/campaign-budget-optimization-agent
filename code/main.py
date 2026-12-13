"""Run the deterministic campaign decision agent over scored requests."""
import argparse
import csv
import json
import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parent
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from data.loader import load_requests
from data.retrieval import retrieve_case_evidence
from engine.comparisons import analyze_comparisons
from engine.allocation import build_decision
from agent.creative import recommend_creative
from agent.rationale import add_context_rationale

PROJECT_ROOT = CODE_DIR.parent
OUTPUT_FIELDS = [
    "case_id", "allocations_json", "unallocated_budget_usd",
    "decision_metrics_json", "creative_recommendations_json",
    "comparisons_json", "evidence_refs_json", "rationale",
]


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def run(input_path=None, output_path=None, trace_dir=None):
    requests = load_requests(input_path)
    output_path = Path(output_path) if output_path else PROJECT_ROOT / "output.csv"
    if not output_path.is_absolute():
        output_path = PROJECT_ROOT / output_path
    if trace_dir:
        trace_dir = Path(trace_dir)
        if not trace_dir.is_absolute():
            trace_dir = PROJECT_ROOT / trace_dir
        trace_dir.mkdir(parents=True, exist_ok=True)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
        writer.writeheader()
        for request in requests:
            evidence = retrieve_case_evidence(request)
            comparisons = analyze_comparisons(request, evidence)
            decision = build_decision(request, evidence, comparisons)
            decision["creative_recommendations"] = recommend_creative(request, evidence, decision)
            existing_refs = {x.get("source_id") for x in decision["evidence_refs"]}
            for recommendation in decision["creative_recommendations"]:
                source_id = recommendation.get("source_id")
                if source_id and source_id not in existing_refs:
                    decision["evidence_refs"].append({
                        "source_id": source_id,
                        "detail": "Creative or video-segment evidence supporting the proposed edit."
                    })
                    existing_refs.add(source_id)
            decision = add_context_rationale(decision, request, evidence)
            writer.writerow({
                "case_id": request["case_id"],
                "allocations_json": _json(decision["allocations"]),
                "unallocated_budget_usd": f'{decision["unallocated"]:.2f}',
                "decision_metrics_json": _json(decision["decision_metrics"]),
                "creative_recommendations_json": _json(decision["creative_recommendations"]),
                "comparisons_json": _json(decision["comparisons"]),
                "evidence_refs_json": _json(decision["evidence_refs"]),
                "rationale": decision["rationale"],
            })
            if trace_dir:
                trace = {
                    "case_id": request["case_id"], "as_of": request["as_of"],
                    "retrieval_counts": {k: len(evidence.get(k, [])) for k in (
                        "scopes", "ads", "deliveries", "outcomes", "secondary_reports",
                        "ad_limits", "ab_tests", "video_segments"
                    )},
                    "candidate_count": decision["candidate_count"],
                    "allocations": decision["allocations"],
                    "unallocated_budget_usd": decision["unallocated"],
                    "comparison_count": len(comparisons),
                    "evidence_ref_count": len(decision["evidence_refs"]),
                }
                with (trace_dir / f'{request["case_id"]}.json').open("w", encoding="utf-8") as tf:
                    json.dump(trace, tf, ensure_ascii=False, indent=2)
    return {"requests": len(requests), "output_path": str(output_path), "trace_dir": str(trace_dir) if trace_dir else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=None)
    parser.add_argument("--output", default=None)
    parser.add_argument("--traces", default="code/traces")
    args = parser.parse_args()
    result = run(args.input, args.output, args.traces)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
