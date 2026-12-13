"""Human-readable rationale helpers."""


def add_context_rationale(decision, request, evidence):
    if not evidence.get("campaign_brief"):
        decision["rationale"] += " Campaign brief file was not found; the request fields and linked evidence were used."
    else:
        decision["rationale"] += " Campaign brief was retrieved and considered alongside the request's success-event definition."
    if decision.get("comparisons"):
        decision["rationale"] += f" {len(decision['comparisons'])} completed comparison(s) available by the cutoff were included for context."
    if decision.get("creative_recommendations"):
        decision["rationale"] += " Creative suggestions are framed as tests, not proven causal improvements."
    return decision
