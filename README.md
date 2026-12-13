# Campaign Budget Optimization Agent

An evidence-driven marketing intelligence and budget allocation system that determines **which campaigns to fund, where to run them, how much to allocate, and when to leave budget unspent.**

Built for the **HackerRank Orchestrate – December 2026 Hackathon** challenge: *Are the Campaigns Working?*

---

## Overview

Marketing teams manage multiple campaigns across different audiences, platforms, markets and creative variations. Choosing where to invest the remaining budget requires more than comparing clicks or impressions.

This project implements a campaign decision-support agent that retrieves historical campaign evidence, evaluates financial and operational constraints, compares advertising performance, and generates budget allocation recommendations.

The system processes **500 scored campaign requests across 30 client campaigns**, using campaign briefs, advertising records, delivery reports, conversion outcomes, secondary metrics, spending restrictions and completed A/B comparisons.

Its primary goal is to make every spending recommendation traceable to available evidence and the client's business objectives.

## Key Capabilities

- **Multi-objective budget optimization:** Supports cost-per-outcome, net-value and maximum-confirmed-outcomes objectives.
- **Evidence-based decisions:** Retrieves historical delivery, outcome and secondary-metric evidence from SQLite databases.
- **Eligibility validation:** Checks campaign ownership, audience, market, placement and scope eligibility.
- **Financial constraint handling:** Evaluates signed spending approvals, indivisible reservations, operational restrictions and finance-only terms.
- **Secondary metric protection:** Checks customer and operational guardrails before recommending spending.
- **Performance analysis:** Calculates cost per outcome, click-through rate, cost per thousand impressions and relevant secondary metrics.
- **Comparison analysis:** Uses completed advertising comparisons to support recommendations and identify where additional testing is appropriate.
- **Creative recommendations:** Uses available ad copy, calls to action and video-segment engagement evidence.
- **Evidence-backed rationale:** Produces explanations and references supporting each recommendation.
- **Budget discipline:** Preserves unallocated budget when evidence, eligibility or authorization does not support additional spending.

## Architecture

The project uses a modular Python architecture that separates data retrieval, decision logic, agent reasoning and evaluation.

```text
campaign-budget-optimization-agent/
│
├── code/
│   ├── agent/
│   │   ├── creative.py
│   │   └── rationale.py
│   │
│   ├── data/
│   │   ├── database.py
│   │   ├── loader.py
│   │   └── retrieval.py
│   │
│   ├── engine/
│   │   ├── allocation.py
│   │   ├── comparisons.py
│   │   ├── eligibility.py
│   │   ├── limits.py
│   │   └── metrics.py
│   │
│   ├── evaluation/
│   │   ├── checks.py
│   │   ├── main.py
│   │   ├── evaluation.md
│   │   └── usage_report.md
│   │
│   ├── tests/
│   ├── main.py
│   └── requirements.txt
│
├── dataset/
│   ├── campaign_briefs/
│   ├── media/
│   ├── marketing_requests.csv
│   ├── sample_marketing_requests.csv
│   ├── sample_output.csv
│   └── SQLite databases
│
├── AGENTS.md
├── README.md
├── SUBMISSION.md
├── problem_statement.md
└── agent_trace_instructions.md
```

### System workflow

```text
Campaign Requests
       |
       v
Request Loader
       |
       v
Evidence Retrieval
       |
       v
Historical Performance Analysis
       |
       v
Eligibility & Funding Validation
       |
       v
Objective-Based Allocation Engine
       |
       v
Comparison & Creative Analysis
       |
       v
Decision Rationale & Evidence References
       |
       v
500 Campaign Decisions
       |
       v
Output Validation & Evaluation
```

## Decision Objectives

The allocation engine supports three distinct client objectives.

### 1. Cost per Outcome

Identifies eligible advertising options based on historical cost per qualifying outcome, subject to the client's budget, minimum-outcome requirements and secondary-metric constraints.

### 2. Net Value

Evaluates reservation-based funding opportunities using the available contribution and incentive terms.

The calculation considers:

- Expected whole qualifying outcomes derived from historical performance.
- Contribution per qualifying outcome.
- Incentive cost.
- Reservation cost.
- Positive net-value requirements.

### 3. Maximum Confirmed Outcomes

Prioritizes eligible opportunities that can produce the greatest number of qualifying outcomes within the available budget and applicable operational constraints.

**Important:** Historical performance is treated as evidence for decision-making, not as a guarantee of future campaign results.

## Data Sources

The project works with the supplied synthetic marketing dataset.

| Data source | Purpose |
|---|---|
| `marketing_requests.csv` | Scored campaign requests and decision constraints |
| `campaign_briefs/` | Client goals, audiences, budgets and success definitions |
| `ads.sqlite` | Client and competitor advertisements |
| `case_scopes.sqlite` | Market, audience, platform and placement eligibility |
| `delivery_report.sqlite` | Historical advertising delivery and spending |
| `outcome_reports.sqlite` | Qualifying outcomes and funnel reports |
| `secondary_reports.sqlite` | Secondary metric observations |
| `ad_limits.sqlite` | Spending restrictions and operational approvals |
| `ab_tests.sqlite` | Completed advertising comparisons |
| `video_segment_metrics.sqlite` | Video engagement and CTA performance |

Evidence is filtered using the request's reporting cutoff to avoid using information that was unavailable at the decision date.

## Technology Stack

| Technology | Application |
|---|---|
| Python | Core implementation and decision logic |
| SQLite | Campaign performance and evidence storage |
| CSV / JSON | Request processing and structured output |
| SQL | Evidence retrieval and filtering |
| `unittest` | Automated testing |
| Git / GitHub | Version control |

The implementation uses a modular, deterministic Python decision engine so that allocation decisions can be reproduced and tested.

## Installation and Setup

### Prerequisites

- Python 3.10 or later
- Git
- Windows, macOS or Linux

### 1. Clone the repository

```bash
git clone https://github.com/Ramkumar64/campaign-budget-optimization-agent.git

cd campaign-budget-optimization-agent
```

### 2. Create a virtual environment

**Windows PowerShell**

```powershell
python -m venv .venv

.venv\Scripts\Activate.ps1
```

**macOS / Linux**

```bash
python3 -m venv .venv

source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r code/requirements.txt
```

### 4. Generate campaign decisions

Run the main agent from the repository root:

```bash
python code/main.py
```

The execution processes the scored requests and generates:

```text
output.csv
```

Execution traces are written to:

```text
code/traces/
```

## Output Format

The generated `output.csv` contains exactly one decision for each scored request.

Required columns:

```text
case_id,
allocations_json,
unallocated_budget_usd,
decision_metrics_json,
creative_recommendations_json,
comparisons_json,
evidence_refs_json,
rationale
```

The output includes:

- Recommended advertisements and placements.
- Recommended spending amounts.
- Unallocated budget.
- Supporting decision metrics.
- Creative recommendations.
- Completed comparison findings or test recommendations.
- Evidence references.
- Decision rationale.

JSON fields follow the challenge output contract, distinguishing empty arrays, pending values and measured zeros.

## Testing and Evaluation

The project includes automated integration and regression tests.

Run the test suite:

```bash
python -m unittest discover -s code/tests -v
```

Run the evaluator:

```bash
python code/evaluation/main.py
```

### Verified execution results

| Validation | Result |
|---|---:|
| Scored requests processed | 500 |
| Unique output case IDs | 500 |
| Sample regression cases matched | 37/37 |
| Automated tests passed | 13/13 |
| Evaluator checks passed | 500/500 |
| CSV JSON validation errors | 0 |

These results reflect the tested dataset and evaluator checks. They do not establish guaranteed future advertising performance or causal effects.

Evaluation reports are generated under:

```text
code/evaluation/evaluation.md
code/evaluation/usage_report.md
```

## Engineering Considerations

The implementation emphasizes:

- Separation of data retrieval and decision logic.
- Historical evidence cutoff enforcement.
- Campaign and placement eligibility.
- Funding restrictions and signed operational terms.
- Reservation-aware financial calculations.
- Secondary metric guardrails.
- Reproducible allocation decisions.
- Automated regression and output validation.

## Current Limitations

- Recommendations are based on the supplied historical and synthetic dataset.
- Historical performance does not guarantee future results.
- Statistical confidence and causal conclusions should not be inferred from raw A/B comparison results without appropriate analysis.
- Creative analysis is limited to the available advertising copy, CTA and video-segment metadata; it does not claim full visual interpretation of every asset.
- The evaluator validates the documented rules and output constraints, not real-world campaign outcomes.

## Future Improvements

- Statistical significance and uncertainty analysis for A/B comparisons.
- Sensitivity analysis for budget and performance assumptions.
- Benchmarking alternative allocation strategies.
- Deeper image and video creative understanding.
- Adaptive decision-making for conflicting or incomplete evidence.
- Interactive campaign performance and allocation dashboards.

## Hackathon Context

**Challenge:** Are the Campaigns Working?

**Event:** HackerRank Orchestrate – December 2026

**Objective:** Build an agent that recommends which advertisements to fund, where to run them, and how to allocate remaining campaign budgets across 30 client campaigns.

The project follows the supplied challenge requirements and generates the required 500-row campaign decision output.

## Author

**Ramkumar**

AI & Data Science Graduate | Software Engineering | AI/ML | Data Engineering

- GitHub: [Ramkumar64](https://github.com/Ramkumar64)
- Portfolio: [ramkumar64.github.io](https://ramkumar64.github.io)
- LinkedIn: [Ram Kumar](https://www.linkedin.com/in/ram-kumar-r-01951636a/)

---

*Built as an evidence-driven campaign budget decision-support system for the HackerRank Orchestrate December 2026 challenge.*
