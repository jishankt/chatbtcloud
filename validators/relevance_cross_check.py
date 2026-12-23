"""
Universal Query-vs-Reply Cross-Checker.
Detects when a deterministic route produced a generic spec dump or answered the
wrong attribute, and re-answers directly from verified RAG facts via LLM + grounding check.
"""

from dataclasses import dataclass
import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_SKIP_PREFIXES = (
    "greeting:",
    "guardrail:",
    "security:",
    "handover:",
    "route:quote:",
    "route:business_info:",
    "route:faq:",
    "route:unverified_product",
    "route:latency_checkin",
    "fallback:",
)

_SPECIFIC_ASK_RE = re.compile(
    r"\b(?:memory|ram|storage|buffer|speed|fast|fastest|weight|heavy|heaviest|lightest|dimensions?|size|sizes|"
    r"warranty|guarantee|bluetooth|wi-?fi|wireless|usb|ethernet|connectivity|"
    r"postscript|scanner|duplex|nozzles?|cartridges?|ink|finish|matte|glossy|"
    r"luster|lustre|resolution|dpi|mac(?:os)?|windows|driver|voltage|power|watt|"
    r"cheapest|lowest\s+price|price|cost|rate|how\s+much)\b",
    re.IGNORECASE,
)

_CONCEPT_GROUPS: List[Tuple[str, re.Pattern, re.Pattern]] = [
    (
        "memory_storage",
        re.compile(r"\b(?:memory|ram|storage|buffer|hdd|ssd)\b", re.I),
        re.compile(r"\b(?:memory|ram|storage|buffer|gb|mb|not\s+specified)\b", re.I),
    ),
    (
        "warranty",
        re.compile(r"\b(?:warranty|guarantee|coverplus)\b", re.I),
        re.compile(r"\b(?:warranty|guarantee|on-?site|carry-?in|months?|years?)\b", re.I),
    ),
    (
        "connectivity",
        re.compile(r"\b(?:bluetooth|wi-?fi|wireless|ethernet|usb|lan|connectivity)\b", re.I),
        re.compile(r"\b(?:bluetooth|wi-?fi|wireless|ethernet|usb|lan|interface|connectivity|does\s+not|not\s+listed)\b", re.I),
    ),
    (
        "os_support",
        re.compile(r"\b(?:macos|mac\s*os|windows\s*1[01]|operating\s+system)\b", re.I),
        re.compile(r"\b(?:macos|mac|windows|operating\s+system|driver|not\s+specified)\b", re.I),
    ),
    (
        "nozzles",
        re.compile(r"\b(?:nozzle|nozzles)\b", re.I),
        re.compile(r"\b(?:nozzle|nozzles|not\s+specified)\b", re.I),
    ),
    (
        "speed_fastest",
        re.compile(r"\b(?:fastest|high\s*speed|print\s*speed|how\s+fast)\b", re.I),
        re.compile(r"\b(?:\d+(?:\.\d+)?\s*(?:s|secs?|seconds?|ppm|ipm|ips|m²/hr|m2/hr)|prints/hour)\b", re.I),
    ),
    (
        "price_cheapest",
        re.compile(r"\b(?:cheapest|lowest\s+price|how\s+much|what\s+is\s+the\s+(?:price|rate)|price|rate)\b", re.I),
        re.compile(r"\b(?:AED\s*[\d,]+|price\s+on\s+request|sales@keplertech\.ae|official\s+(?:commercial\s+)?quot(?:e|ation))\b", re.I),
    ),
    (
        "weight_lightest",
        re.compile(r"\b(?:weight|lightest|heaviest|how\s+heavy|kg|kilograms?)\b", re.I),
        re.compile(r"\b(?:\d+(?:\.\d+)?\s*(?:kg|g|lbs?)|weight\s+is\s+not\s+specified|not\s+specified)\b", re.I),
    ),
    (
        "resolution_dpi",
        re.compile(r"\b(?:dpi|resolution|print\s+resolution)\b", re.I),
        re.compile(r"\b(?:\d[\d,]*\s*[x×]\s*\d[\d,]*|\d+\s*dpi|not\s+specified)\b", re.I),
    ),
]

_PRICE_NUM_RE = re.compile(r"\bAED\s*([\d,]+(?:\.\d+)?)", re.I)
_UNIT_NUM_RE = re.compile(
    r"\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:kg|g|ml|l|gb|mb|dpi|ppm|ipm|ips|mm|cm|m|inch(?:es)?|secs?|seconds?|months?|years?)\b",
    re.I,
)


@dataclass
class CrossCheckResult:
    ok: bool
    reason: str = ""
    expected_focus: str = ""


_MODEL_EXTRACT_RE = re.compile(
    r"\b(sc-[tpf]\d{3,5}[a-z]{0,2}|wf-[cm]\d{3,5}[a-z]*|am-c\d{3,5}|em-c\d{3,5}|"
    r"ds-\d{3,5}[a-z]*|cx-?02w?|cy-?02|cz-?01)\b",
    re.IGNORECASE,
)

_UNVERIFIED_BRAND_RE = re.compile(
    r"\b(?:canon|pixma|hp|hewlett[\s\-]packard|designjet|brother|xerox|ricoh|kyocera|fujifilm|konica|lexmark)\b",
    re.IGNORECASE,
)

_DANGLING_PRICE_RE = re.compile(
    r"(?:,\s*|\s+)(?:at\s+an\s+affordable\s+price\s+of|for\s+a\s+price\s+of|priced\s+at|for\s+AED|starting\s+at)\s*(?=[.,;:]|$)",
    re.IGNORECASE,
)


def sanitize_llm_reply(text: str) -> str:
    """Removes empty-price dangling fragments and excess punctuation from LLM replies."""
    if not text:
        return text
    cleaned = _DANGLING_PRICE_RE.sub("", text)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    cleaned = re.sub(r"\.\s*\.", ".", cleaned)
    return cleaned.strip()


def check_query_reply_alignment(
    query: str,
    reply: str,
    source: str = "",
    prev_bot_reply: str = "",
) -> CrossCheckResult:
    """Checks whether `reply` actually addresses what `query` asked."""
    q = (query or "").strip()
    r = (reply or "").strip()
    src = (source or "").strip()
    if not q or not r or src.startswith(_SKIP_PREFIXES):
        return CrossCheckResult(ok=True)

    ql = q.lower()
    rl = r.lower()

    # -1a. Unexpected application/category reset on a constraint or photo follow-up
    if (
        (
            "please select your application" in rl
            or "what type of printing solution are you looking for" in rl
            or "which technical cad category fits" in rl
            or "how can i best assist you with kepler tech printing equipment" in rl
        )
        and re.search(r"\b(?:width|inch|canvas|studio|passport|headshot|photo|better|which\s+one|choose|low[-\s]*volume|high[-\s]*volume|rate|price|cost|much|quote|quotation|available|stock)\b|\d+\s*(?:\"|in\b|inch)", ql)
    ):
        return CrossCheckResult(ok=False, reason="unexpected_category_reset", expected_focus="context_followup")

    # -1b. Questioned / negated CAD keyword hijacked into CAD T-Series answer
    if (
        re.search(r"\b(?:falling\s+in\s+cad|why\s+cad|not\s+cad|in\s+cad\s+cat[ae]gor)\b", ql)
        and "t-series" in rl
    ):
        return CrossCheckResult(ok=False, reason="misrouted_negated_category", expected_focus="photo_clarification")

    # -1e. Off-catalogue competitor brand hallucination (e.g. Canon, HP, Brother, Xerox)
    if (
        _UNVERIFIED_BRAND_RE.search(r)
        and not _UNVERIFIED_BRAND_RE.search(q)
        and not src.startswith(("route:competitor_refusal", "guardrail:"))
    ):
        return CrossCheckResult(ok=False, reason="unverified_brand_hallucination", expected_focus="kepler_catalogue_only")

    # -1c. "Which one is better / would you choose?" / "recommend and why" check
    _asks_choice = bool(re.search(r"\b(?:which\s+(?:one\s+|of\s+these\s+)?(?:is\s+better|would\s+you\s+(?:choose|recommend|pick))|which\s+should\s+i\s+(?:choose|pick|buy)|choose\s+(?:either|one|between)|why\s+(?:did\s+you|you)\s+suggest)\b", ql))
    if _asks_choice:
        r_models = {m.upper().replace(" ", "") for m in _MODEL_EXTRACT_RE.findall(r)}
        if len(r_models) < 2 and not re.search(r"\b(?:recommend|choose|pick|best\s+for|better\s+for|ideal\s+for)\b", rl):
            return CrossCheckResult(ok=False, reason="comparison_needs_both_models", expected_focus="comparison")
        if not re.search(r"\b(?:i\s+(?:would\s+)?recommend|we\s+recommend|best\s+choice|better\s+(?:choice|option|fit)|is\s+better\s+for|for\s+low[-\s]*volume.*choose|choose\s+the)\b", rl):
            return CrossCheckResult(ok=False, reason="comparison_needs_choice_rationale", expected_focus="choice_rationale")

    # -1c2. Multi-model recommendation + "and why" missing rationale
    if re.search(r"\b(?:which\s+models?\s+would\s+you\s+recommend|recommend\b.*\band\s+why)\b", ql):
        r_models = {m.upper().replace(" ", "") for m in _MODEL_EXTRACT_RE.findall(r)}
        if len(r_models) < 2 or not re.search(r"\b(?:because|ideal\s+for|best\s+for|designed\s+for|entry|production|dual[-\s]*roll|compact)\b", rl):
            return CrossCheckResult(ok=False, reason="recommendation_missing_rationale", expected_focus="models_and_why")
    if prev_bot_reply and r == prev_bot_reply.strip() and len(r) > 40:
        return CrossCheckResult(ok=False, reason="repeated_previous_reply", expected_focus="followup")

    # -1d. Repetition complaint ("Why you sending the same answer in mutiple time")
    if re.search(r"\b(?:same\s+answer|sending\s+the\s+same|stop\s+repeating|multiple\s+time)\b", ql):
        if "apologize" not in rl and "sorry" not in rl and "sales@keplertech.ae" not in rl:
            return CrossCheckResult(ok=False, reason="repetition_complaint_needs_apology", expected_focus="apology_and_clarify")
        return CrossCheckResult(ok=True)

    # 0a. Explicit brand mismatch (e.g. asked "cheapest citizen..." -> replied with Epson only)
    if "citizen" in ql and "epson" not in ql and "epson" in rl and "citizen" not in rl:
        return CrossCheckResult(ok=False, reason="brand_mismatch:expected_citizen", expected_focus="citizen")
    if "epson" in ql and "citizen" not in ql and "citizen" in rl and "epson" not in rl:
        return CrossCheckResult(ok=False, reason="brand_mismatch:expected_epson", expected_focus="epson")

    # 0b. Explicit model-code mismatch (e.g. asked "SC-T3700E" -> replied with "SC-T5700D" only)
    q_models = {m.upper().replace(" ", "") for m in _MODEL_EXTRACT_RE.findall(q)}
    if q_models:
        r_models = {m.upper().replace(" ", "") for m in _MODEL_EXTRACT_RE.findall(r)}
        if r_models and not (q_models & r_models):
            return CrossCheckResult(
                ok=False,
                reason=f"model_mismatch:expected_{','.join(sorted(q_models))}",
                expected_focus=",".join(sorted(q_models)),
            )

    # 1. Generic spec dump returned for a specific attribute question
    if "Here are the verified specifications" in r and _SPECIFIC_ASK_RE.search(q):
        m = _SPECIFIC_ASK_RE.search(q)
        return CrossCheckResult(
            ok=False,
            reason="generic_spec_dump_for_specific_question",
            expected_focus=m.group(0) if m else "",
        )

    # 2. Specific concept asked by customer is absent from reply (keyword collision)
    for cname, q_pat, r_pat in _CONCEPT_GROUPS:
        if q_pat.search(q) and not r_pat.search(r):
            return CrossCheckResult(
                ok=False,
                reason=f"missing_requested_concept:{cname}",
                expected_focus=cname,
            )

    return CrossCheckResult(ok=True)


def _numbers_grounded(candidate: str, ground_text: str) -> bool:
    """Ensures any AED price or unit-bearing measurement in candidate exists in ground_text."""
    norm_ground = re.sub(r"[\s,]+", "", ground_text).lower()
    for m in _PRICE_NUM_RE.finditer(candidate):
        num = m.group(1).replace(",", "")
        if num not in norm_ground:
            return False
    for m in _UNIT_NUM_RE.finditer(candidate):
        num = m.group(1).replace(",", "")
        if num not in norm_ground:
            return False
    return True


def reconcile_with_rag_llm(
    query: str,
    draft_reply: str,
    source: str,
    ollama_client: Any,
    reason: str = "",
    timeout_seconds: float = 12.0,
    recent_history: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[str, bool]:
    """
    Re-answers `query` using verified RAG facts + LLM when cross-check detects a mismatch,
    and validates the generated output against RAG facts before returning.
    """
    if reason == "repetition_complaint_needs_apology":
        return (
            "I sincerely apologize for repeating the same response. Let me reset and help you directly — "
            "please share the exact print size or model you're looking for (for example, 4×6″/6×8″ instant event photos or 13″/24″ studio fine art), "
            "or reach our specialist team at sales@keplertech.ae or +971 4 323 1008.",
            True,
        )

    if not ollama_client:
        return draft_reply, False

    try:
        from rag.router import extract_sku, infer_rag_intent, route_and_retrieve
        r_intent = "product_specific" if (_SPECIFIC_ASK_RE.search(query or "") or reason in ("unexpected_category_reset", "comparison_needs_both_models", "comparison_needs_choice_rationale", "recommendation_missing_rationale")) else infer_rag_intent(query, hint_intent="product_specific")
        _rag_q = query
        if reason == "misrouted_negated_category":
            _rag_q = re.sub(r"\b(?:falling\s+in\s+cad|cad|cat[ae]gor\w*)\b", " ", query or "", flags=re.IGNORECASE).strip() or "photo printer"
            r_intent = "product_specific"
        elif reason in ("unexpected_category_reset", "comparison_needs_both_models", "comparison_needs_choice_rationale", "recommendation_missing_rationale", "repeated_previous_reply") and recent_history:
            _prev_ctx = " ".join(str(t.get("content") or "")[:160] for t in recent_history[-4:])
            _rag_q = f"{query} {_prev_ctx}".strip()
        r_res = route_and_retrieve(_rag_q, intent=r_intent)
        if not r_res.records and draft_reply:
            _draft_sku = extract_sku(draft_reply)
            if _draft_sku:
                r_res = route_and_retrieve(_draft_sku, intent="product_specific")
        records_for_prompt = list(r_res.records[:4])

        # Ensure all explicitly mentioned/compared models are included in records_for_prompt
        _mentioned_models = list(dict.fromkeys(m.upper().replace(" ", "") for m in _MODEL_EXTRACT_RE.findall(query or "")))
        if len(_mentioned_models) < 2 and recent_history:
            _hist_txt = " ".join(str(t.get("content") or "") for t in recent_history[-2:])
            for _hm in _MODEL_EXTRACT_RE.findall(_hist_txt):
                _nu = _hm.upper().replace(" ", "")
                if _nu not in _mentioned_models:
                    _mentioned_models.append(_nu)
        if _mentioned_models and reason in ("comparison_needs_choice_rationale", "comparison_needs_both_models", "unexpected_category_reset"):
            _exact_recs = []
            _seen_ids = set()
            for _mm in _mentioned_models[:3]:
                _mr = route_and_retrieve(_mm, intent="product_specific")
                if _mr.records:
                    _r0 = _mr.records[0]
                    _rid = _r0.get("id") if isinstance(_r0, dict) else str(_r0)
                    if _rid not in _seen_ids:
                        _seen_ids.add(_rid)
                        _exact_recs.append(_r0)
            if _exact_recs:
                records_for_prompt = _exact_recs + [r for r in records_for_prompt if (r.get("id") if isinstance(r, dict) else None) not in _seen_ids]

        # Enforce explicit width filter (e.g., 36-inch should not return 24-inch SC-T3100)
        _w_match = re.search(r"\b(24|36|44|64)\s*(?:\"|''|″|-?inch(?:es)?|in\b)", query or "", re.I)
        if _w_match and records_for_prompt:
            _want_w = _w_match.group(1)
            _w_filtered = [
                r for r in records_for_prompt
                if isinstance(r, dict) and (
                    _want_w in str(r.get("max_print_width", ""))
                    or _want_w in str(r.get("paper_format", ""))
                    or _want_w in str(r.get("supported_sizes", ""))
                    or f"{_want_w}-inch" in json.dumps(r, default=str).lower()
                    or f"{_want_w}\"" in json.dumps(r, default=str).lower()
                )
            ]
            if _w_filtered:
                records_for_prompt = _w_filtered
        records_for_prompt = records_for_prompt[:3]
        if not extract_sku(query or "") and any(b in (query or "").lower() for b in ("citizen", "epson")):
            from rag.hierarchical_retriever import hierarchical_retriever
            t2 = hierarchical_retriever.tier2(query)
            if t2:
                records_for_prompt = list(t2[:1]) + records_for_prompt[:2]
        _compact_recs = []
        for _rec in records_for_prompt:
            if isinstance(_rec, dict) and len(records_for_prompt) > 1:
                _c = {k: v for k, v in _rec.items() if k not in ("consumables", "brochure_url", "product_url", "vat_note")}
                _compact_recs.append(_c)
            else:
                _compact_recs.append(_rec)
        rag_json = json.dumps(
            _compact_recs, ensure_ascii=False, separators=(",", ":"), default=str
        )[:3400]
    except Exception as exc:
        logger.debug(f"[CROSS-CHECK] RAG retrieval failed: {exc}")
        return draft_reply, False

    if not r_res.records:
        return draft_reply, False

    _hist_lines = []
    for _t in (recent_history or [])[-4:]:
        _role = "Customer" if _t.get("role") == "user" else "Assistant"
        _txt = str(_t.get("content") or "").strip().replace("\n", " ")[:180]
        if _txt:
            _hist_lines.append(f"{_role}: {_txt}")
    _hist_block = ("RECENT_CONVERSATION:\n" + "\n".join(_hist_lines) + "\n\n") if _hist_lines else ""

    _bad_draft_reasons = ("model_mismatch", "brand_mismatch", "unexpected_category_reset", "misrouted_negated_category", "comparison_needs_both_models", "comparison_needs_choice_rationale", "recommendation_missing_rationale", "repeated_previous_reply")
    _prev_txt = "(omitted due to mismatch)" if reason.startswith(_bad_draft_reasons) else draft_reply[:1000]
    _extra_note = ""
    if reason == "misrouted_negated_category":
        _extra_note = "Clarify clearly that passport/photo printing belongs to Photo & Instant Print (e.g. Citizen dye-sub or Epson Photo), NOT CAD/Technical (T-Series), and answer with the relevant photo printer from VERIFIED_RAG_FACTS.\n"
    elif reason in ("comparison_needs_choice_rationale", "comparison_needs_both_models"):
        _extra_note = "The customer explicitly asked you to CHOOSE the best option for their stated workload (e.g., low-volume vs high-volume) and explain WHY. Pick ONE recommended model from VERIFIED_RAG_FACTS (never output just a neutral table) and give 2-3 concrete reasons from verified specs. If the customer also asked for ink/supplies, include the compatible ink/consumables for the chosen model from VERIFIED_RAG_FACTS or PREVIOUS_DRAFT.\n"
    elif reason == "recommendation_missing_rationale":
        _extra_note = "The customer asked which models you recommend AND WHY. List the relevant matching models from VERIFIED_RAG_FACTS (up to 3) with a short, specific reason for each based on verified specs (speed, ink capacity, dual-roll, footprint). Respect the customer's exact width requirement (e.g. 36-inch); never recommend a smaller width model.\n"
    prompt = (
        f"{_hist_block}"
        f"Customer question: \"{query}\"\n"
        f"Cross-check note: The previous draft did not directly answer what the customer asked ({reason}).\n"
        f"{_extra_note}\n"
        f"VERIFIED_RAG_FACTS:\n{rag_json}\n\n"
        f"PREVIOUS_DRAFT:\n{_prev_txt}\n\n"
        "Instructions:\n"
        "1. Answer ONLY what the customer actually asked, in 1 to 3 clear, natural sentences (plain text, no markdown asterisks).\n"
        "2. Use ONLY facts, model codes, prices, and measurements present in VERIFIED_RAG_FACTS or PREVIOUS_DRAFT. Never mention non-Kepler brands (such as Canon, HP, Brother, Xerox, or Ricoh), and never mention a price if price is null or missing.\n"
        "3. If the specific detail the customer asked for is missing from VERIFIED_RAG_FACTS, state plainly that it is not specified in our official catalogue. Do NOT add generic 'feel free to contact us at sales@keplertech.ae' lines when you already answered the question.\n"
        "4. When comparing models for speed/price/weight, pick the true best match (e.g. fastest print speed in seconds) from VERIFIED_RAG_FACTS.\n"
        "5. Return ONLY the customer-facing reply."
    )

    try:
        res = ollama_client.compose(
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise, helpful Kepler Tech Dubai sales specialist. Answer the customer's exact question strictly from verified facts.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            timeout_seconds=timeout_seconds,
        )
        cand = (res.get("response") or "").strip() if isinstance(res, dict) else ""
        if not res or not res.get("success") or len(cand) < 12:
            return draft_reply, False

        cand = re.sub(r"\*\*([^*]+)\*\*", r"\1", cand).strip()
        cand = sanitize_llm_reply(cand)
        if _UNVERIFIED_BRAND_RE.search(cand) and not _UNVERIFIED_BRAND_RE.search(rag_json):
            logger.warning("[CROSS-CHECK] LLM candidate mentioned unverified competitor brand; rejecting.")
            return draft_reply, False
        if not _numbers_grounded(cand, rag_json + "\n" + (draft_reply or "")):
            logger.warning("[CROSS-CHECK] LLM candidate failed numeric grounding check; keeping safe draft.")
            if reason == "misrouted_negated_category":
                return (
                    "Passport and studio photo printing belongs to our Photo & Instant Print category "
                    "(such as Citizen CZ-01 / CX-02 for instant prints or Epson SureColor SC-P700 for studio A3+ prints), "
                    "not Technical CAD (T-Series). Which print size do you need?",
                    True,
                )
            return draft_reply, False

        logger.info(f"[CROSS-CHECK] Reconciled mismatch ({reason}) via RAG+LLM.")
        return cand, True
    except Exception as exc:
        logger.warning(f"[CROSS-CHECK] LLM reconcile failed: {exc}")
        return draft_reply, False
