# Campaign Allocation Agent

A deterministic Python solution for the HackerRank Orchestrate December 2026 challenge, “Are the Campaigns Working?”

## Requirements

- Python 3.10+
- No third-party Python packages (standard library only)

## Run

From the repository root:

```powershell
python code/main.py --input dataset/marketing_requests.csv --output output.csv --traces code/traces
```

The run processes the 500 scored requests, writes `output.csv`, and emits one JSON decision trace per case under `code/traces/`.

## Evaluate

```powershell
python code/evaluation/main.py
```

The evaluator writes one verdict per scored case to `code/evaluation/evaluation.md`.

## Design

- SQLite retrieval is scoped to the request's `case_id`, campaign, delivery scope and `as_of` publication cutoff.
- Outcome report selection prefers final unique/reconciled reports and excludes operational dashboard exports.
- Secondary reports retain pending status when their settlement date is after the cutoff.
- Eligibility and dated spend constraints are evaluated separately from performance.
- The allocator supports cost-per-outcome ranking, indivisible max-confirmed-outcome reservations, and finance-term net-value reservations.
- Completed comparisons are reconstructed from assigned delivery IDs and arm IDs. The output distinguishes measured findings from proposed creative changes.
- Creative recommendations are conservative suggestions grounded in available ad copy/CTA and video-segment engagement metadata. No unprovided visual interpretation is claimed.
- Historical metrics are observations, not forecasts. Missing spend approvals, pending secondary checks, and unsupported options remain unallocated.

## Reproducibility

The solution uses no external APIs or hosted models. It is deterministic for the supplied inputs and uses no nondeterministic sampling.
