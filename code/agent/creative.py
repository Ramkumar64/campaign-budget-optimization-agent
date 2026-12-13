"""Evidence-linked creative recommendations."""
import re


def _timestamp(ms):
    seconds = max(0, int(ms // 1000))
    return f"{seconds//60:02d}:{seconds%60:02d}"


def recommend_creative(request, evidence, decision):
    question = (request.get("question") or "").lower()
    wants_creative = any(k in question for k in ("creative", "test", "opening", "edit", "what to keep", "what exactly", "new creative", "repeat it"))
    if not wants_creative:
        return []
    ads = {x["ad_id"]: x for x in evidence.get("ads", [])}
    delivery_to_ad = {x["delivery_id"]: x["ad_id"] for x in evidence.get("deliveries", [])}
    segments = evidence.get("video_segments", [])
    recommendations = []
    for alloc in decision.get("allocations", []):
        ad_id = alloc["ad_variant_id"]
        ad = ads.get(ad_id, {})
        relevant = [x for x in segments if delivery_to_ad.get(x["delivery_id"]) == ad_id]
        if relevant:
            best = max(relevant, key=lambda x: ((x.get("cta_clicks") or 0) / max(1, x.get("playbacks_at_start") or 0), x.get("cta_clicks") or 0))
            start = _timestamp(best["segment_start_ms"])
            end = _timestamp(best["segment_end_ms"])
            copy = (ad.get("ad_copy") or "").strip()
            cta = (ad.get("cta") or "").strip()
            recommendations.append({
                "ad_variant_id": ad_id, "element": "video segment / opening",
                "reference": f"{start}–{end}",
                "proposed_change": "Test bringing the strongest observed segment earlier while preserving the current offer and CTA.",
                "reason": f"The linked segment recorded {best.get('cta_clicks')} CTA clicks from {best.get('playbacks_at_start')} playbacks at segment start. Keep the qualifying outcome and secondary metric as the decision criteria.",
                "source_id": best.get("segment_report_id"),
            })
        elif ad:
            recommendations.append({
                "ad_variant_id": ad_id, "element": "copy and call to action",
                "reference": (ad.get("ad_copy") or "")[:180],
                "proposed_change": "Keep the approved claim and test one clearer benefit-led opening line; retain the current CTA for a controlled comparison.",
                "reason": f"Current CTA: {ad.get('cta') or 'not specified'}. Isolate the copy change and judge it on confirmed qualifying outcomes and the secondary limit.",
                "source_id": ad_id,
            })
    return recommendations[:3]
