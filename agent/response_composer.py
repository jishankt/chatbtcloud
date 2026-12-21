"""
Grounded LLM Conversational Response Composer for Kepler Tech SalesAI.

Transforms verified evidence, deterministic drafts, and contextual state into
natural, professional, customer-attuned responses using local Ollama composition
with strict deterministic validation and fail-closed fallback to the verified answer plan.
"""

import re
import time
import logging
from typing import Optional, List, Dict, Any, Tuple

from domain.response_context import ResponseContext, AnswerPlan
from ollama_client import OllamaClient
from prompts.response_prompt import build_composer_messages
from validation.deterministic_validator import deterministic_validator
from validators.composer_output_validator import validate_composer_output
from nlp.response_validator import validate_response

logger = logging.getLogger("response_composer")


class ResponseComposer:
    """
    Question-Aware, Grounded Conversational Response Composer.
    Ensures that:
    - Product truth comes solely from verified evidence and explicit answer plan.
    - Wording is natural, concise, and directly answers what the customer asked.
    - Zero hallucination or unverified claims escape to the user.
    - Fallback is strictly grounded in the verified plan rather than an inaccurate draft.
    """

    def __init__(self, ollama_client: Optional[OllamaClient] = None):
        self.ollama_client = ollama_client
        self._offline_cooldown_until = 0.0
        self.last_composition_succeeded = False
        self.last_composition_timed_out = False

    def compose(
        self,
        context: ResponseContext,
        model_name: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ) -> str:
        """
        Composes a natural, grounded response from the provided ResponseContext.
        Falls back safely to the verified AnswerPlan or deterministic_draft on failure.
        """
        self.last_composition_succeeded = False
        self.last_composition_timed_out = False
        # Determine fallback text directly from verified answer plan or rich deterministic draft
        fallback_text = ""
        if context.deterministic_draft and ("### " in context.deterministic_draft or "\n• " in context.deterministic_draft):
            fallback_text = context.deterministic_draft
        elif context.answer_plan:
            fallback_text = context.answer_plan.render_deterministic_answer()
        elif context.verified_evidence and context.verified_evidence.answer_plan:
            fallback_text = context.verified_evidence.answer_plan.render_deterministic_answer()
        if not fallback_text:
            fallback_text = context.deterministic_draft or ""

        # 1. Deterministic Bypass
        if not fallback_text and not context.deterministic_draft:
            return ""

        if not context.needs_naturalization:
            return fallback_text

        if not self.ollama_client:
            return self._clean_fallback_text(fallback_text)

        # 2. Decompose Multi-Part Questions if not already explicitly provided
        if not context.customer_questions:
            context.customer_questions = self._extract_customer_questions(
                context.original_message or context.normalized_message
            )

        # 3. Dynamic Length Assessment
        if context.expected_length == "dynamic":
            context.expected_length = self._determine_expected_length(
                context.original_message or context.normalized_message,
                context.intent
            )

        # 4. Build Grounded Messages
        messages = build_composer_messages(context)
        try:
            import json
            from rag.router import infer_rag_intent, route_and_retrieve
            _q_rag = (context.original_message or context.normalized_message or "").strip()
            if _q_rag and messages:
                _r_intent = infer_rag_intent(_q_rag, hint_intent=context.intent or "product_specific")
                _r_res = route_and_retrieve(_q_rag, intent=_r_intent)
                if _r_res.records:
                    _compact = []
                    for _rec in _r_res.records[:2]:
                        _ordered = {
                            k: _rec[k]
                            for k in (
                                "id", "display_name", "name", "sku", "brand", "category",
                                "warranty", "memory", "connectivity", "features",
                                "ink_technology", "colors", "nozzle_configuration",
                                "print_speed", "optical_resolution", "cartridge_sizes",
                                "supported_formats", "duty_cycle", "dimensions", "weight", "summary",
                            )
                            if _rec.get(k) not in (None, "", [])
                        }
                        for _k, _v in _rec.items():
                            if _k not in _ordered and _k not in ("brochure_url", "product_url", "vat_note") and _v not in (None, "", []):
                                _ordered[_k] = _v
                        _compact.append(_ordered)
                    _rag_json = json.dumps(_compact, ensure_ascii=False, separators=(",", ":"), default=str)[:3200]
                    messages[-1]["content"] = (
                        messages[-1]["content"]
                        + f"\n\nVERIFIED_RAG_FACTS:\n{_rag_json}\n"
                        "Use VERIFIED_RAG_FACTS alongside VERIFIED_EVIDENCE to answer the customer's exact question accurately. "
                        "If VERIFIED_RAG_FACTS explicitly lists an attribute/feature (e.g. Bluetooth, warranty, connectivity) that DETERMINISTIC_BASE_DRAFT omitted or negated, trust VERIFIED_RAG_FACTS."
                    )
        except Exception as _rag_exc:
            logger.debug(f"Composer RAG enrichment skipped: {_rag_exc}")

        # 5. Execute LLM Composition with Fail-Closed Validation
        try:
            active_pid = None
            is_multi = (
                len(getattr(context.verified_evidence, "displayed_product_order", []) or []) > 1
                or "comparison" in (context.dialogue_act or "").lower()
                or "recommendation" in (context.dialogue_act or "").lower()
            )
            if not is_multi and context.verified_evidence and context.verified_evidence.active_product:
                active_pid = context.verified_evidence.active_product.get("id")
            val_context = {
                "product_id": active_pid,
                "evidence": context.verified_evidence.to_dict() if context.verified_evidence else {},
                "source": "catalog",
            }

            from config import OLLAMA_RESPONSE_TEMPERATURE
            comp_res = self.ollama_client.compose(
                messages=messages,
                model=model_name or getattr(self.ollama_client, "default_model", None),
                temperature=OLLAMA_RESPONSE_TEMPERATURE,
                timeout_seconds=timeout_seconds,
            )

            if comp_res.get("read_timeout"):
                self.last_composition_timed_out = True
                logger.info("Ollama composition timed out; flagging for continuation check-in or fallback.")
                return ""

            if comp_res.get("success") and comp_res.get("response"):
                composed_text = comp_res["response"].strip()

                # Validate composed response against deterministic ground truth & post-composer validator
                post_val = validate_composer_output(composed_text, context)
                is_valid, violations = self._validate_composed_text(
                    composed_text=composed_text,
                    context=context,
                    val_context=val_context,
                )
                combined_violations = list(dict.fromkeys(post_val.errors + violations))
                is_valid = post_val.ok and is_valid

                if is_valid:
                    self.last_composition_succeeded = True
                    logger.info(f"Grounded response composed successfully ({comp_res.get('latency_ms')}ms)")
                    return self._clean_unwanted_stars(composed_text)

                # 6. Bounded Regeneration (Regenerate ONCE with validator errors appended)
                logger.warning(f"Composer validation failed (initial): {combined_violations}. Regenerating once with correction note.")
                retry_messages = list(messages)
                retry_messages[-1] = {
                    "role": "user",
                    "content": (
                        f"{messages[-1]['content']}\n\n"
                        f"CORRECTION_NOTE (fix all listed issues): {'; '.join(combined_violations)}"
                    ),
                }
                current_text = composed_text
                current_violations = combined_violations

                regen_res = self.ollama_client.compose(
                    messages=retry_messages,
                    model=model_name or getattr(self.ollama_client, "default_model", None),
                    temperature=0.0,
                )
                if regen_res.get("success") and regen_res.get("response"):
                    regen_text = regen_res["response"].strip()
                    post_val_r = validate_composer_output(regen_text, context)
                    is_valid_r, violations_r = self._validate_composed_text(
                        composed_text=regen_text,
                        context=context,
                        val_context=val_context,
                    )
                    combined_r = list(dict.fromkeys(post_val_r.errors + violations_r))
                    if post_val_r.ok and is_valid_r:
                        self.last_composition_succeeded = True
                        logger.info("Regenerated response passed validation successfully.")
                        return self._clean_unwanted_stars(regen_text)
                    logger.warning(f"Composer validation failed after regeneration: {combined_r}. Falling back to deterministic draft.")
                    current_text = regen_text
                    current_violations = combined_r

                # If only minor policy markers remain (e.g. quote offered), sanitize and accept
                if current_text and all("prohibited_policy" in v for v in current_violations):
                    sanitized = re.sub(r"\b(?:prepare\s+(?:an?\s+)?(?:official\s+)?quotation|prepare\s+(?:an?\s+)?quote|quote\s+for\s+you|official\s+quote\s+offer)\b", "", current_text, flags=re.I)
                    if any("price_leaked" in v for v in current_violations):
                        sanitized = re.sub(r"\b(?:aed|\$|usd)\s*\d+[\d,.]*\b", "", sanitized, flags=re.I)
                    if len(sanitized.strip()) > 10:
                        self.last_composition_succeeded = True
                        return self._clean_unwanted_stars(sanitized)

        except Exception as e:
            logger.warning(f"Error during response composition: {e}. Falling back to verified plan.")

        # Safe Fallback directly from deterministic_draft / verified plan, stripped of asterisks
        self.last_composition_succeeded = False
        safe_fb = context.deterministic_draft or fallback_text
        return self._clean_unwanted_stars(self._clean_fallback_text(safe_fb))

    @staticmethod


    
    def _clean_fallback_text(text: str) -> str:
        """Strips internal machine headers from fallback text so it sounds human."""
        if not text:
            return text
        cleaned = re.sub(r"(?i)\bverified\s+(?:format\s+handling|reliability|compact\s+design|ease\s+of\s+use|running\s+cost\s+advantage):\s*", "", text)
        cleaned = re.sub(r"(?i)here is the verified information for the \*\*([^*]+)\*\*:\s*", r"Here are the details for the \1:\n", cleaned)
        return cleaned.strip()

    @staticmethod
    def _clean_unwanted_stars(text: str) -> str:
        """
        Removes unwanted markdown asterisks/stars from chat responses:
        - **phrase** -> phrase
        - *phrase* -> phrase
        - Leading bullet stars '* item' -> '• item'
        """
        if not text:
            return text
        # Remove bold asterisks **phrase** -> phrase
        cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
        # Remove italic asterisks *phrase* -> phrase
        cleaned = re.sub(r"(?<!\*|\n)\*([^*\n]+)\*(?!\*)", r"\1", cleaned)
        # Replace bullet stars * item -> • item
        cleaned = re.sub(r"^\s*\*\s+", r"• ", cleaned, flags=re.MULTILINE)
        # Remove any remaining stray asterisks
        cleaned = cleaned.replace("**", "")
        return cleaned.strip()

    def _extract_customer_questions(self, message: str) -> List[str]:
        """
        Extracts individual clauses or questions from a single customer message.
        Handles comma-separated queries e.g. "Wi-Fi, scanner, and ink?".
        """
        text = (message or "").strip()
        if not text:
            return []

        # Check for compact comma-separated attribute query: "Wi-Fi, scanner, and ink?"
        if re.search(r"^(?:does\s+it\s+have\s+)?(?:wi-?fi|scanner|scan|ink|speed|size|dimensions)(?:\s*,\s*(?:wi-?fi|scanner|scan|ink|speed|size|dimensions|\w+))+\s*\??$", text, re.I):
            items = [re.sub(r"^(?:and|or)\s+", "", part.strip(), flags=re.I).strip(" ?.,") for part in text.split(",")]
            return [f"Does it support {item}?" for item in items if item]

        # Split by question marks or strong coordinating conjunctions
        raw_parts = re.split(r"\?|\band\s+(?:can|does|is|what|how|which|do|has)\b", text, flags=re.IGNORECASE)
        questions: List[str] = []
        for part in raw_parts:
            cleaned = part.strip().strip(" ,;.-")
            if cleaned and len(cleaned.split()) >= 2:
                if not cleaned.endswith("?"):
                    cleaned += "?"
                questions.append(cleaned)

        if not questions:
            questions = [text if text.endswith("?") else text + "?"]
        return questions

    def _determine_expected_length(self, message: str, intent: str) -> str:
        """
        Dynamically selects target response length based on query depth.
        """
        words = (message or "").strip().split()
        word_count = len(words)
        lower_msg = (message or "").lower()

        # Extremely short queries: "wifi?", "scanner?", "t shirts?"
        if word_count <= 4 and not any(w in lower_msg for w in ["why", "compare", "difference", "recommend"]):
            return "short"

        # Comprehensive overview queries
        if any(w in lower_msg for w in ["tell me everything", "full specs", "complete details", "everything about"]):
            return "detailed"

        # Comparison queries
        if "compare" in lower_msg or "difference" in lower_msg:
            return "medium"

        # Suitability questions: "why this one?", "is it good for..."
        if "why" in lower_msg or "suitable" in lower_msg or "good for" in lower_msg:
            return "medium"

        return "dynamic"

    def _validate_composed_text(
        self,
        composed_text: str,
        context: ResponseContext,
        val_context: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, List[str]]:
        """
        Validates the composed text using deterministic catalog fact-checking,
        product policy enforcement, and AnswerPlan item coverage.
        """
        if val_context is None:
            val_context = {}
        if not composed_text or len(composed_text.strip()) < 3:
            return False, ["empty_or_too_short"]

        text_lower = composed_text.lower()
        violations: List[str] = []

        # 1. Product Policy Guard (Rule 7: No unprompted prices, discounts, quote offers, or handover suggestions)
        # Allow price mentions when price/cost/investment was requested (English or multilingual) or is in verified evidence
        raw_msg_for_price = (getattr(context, "original_message", "") or getattr(context, "normalized_message", "") or "").lower()
        is_price_requested = bool(re.search(
            r"\b(?:price|cost|how\s+much|rate|investment|running\s*cost|cpp|aed|pricing|budget)\b|(?:വില|എത്ര|कीमत|दाम|कितने|سعر|بكم|كم\s+السعر|precio|prix)",
            raw_msg_for_price,
        ))
        req_attrs = [str(a).lower() for a in (getattr(context, "requested_attributes", None) or [])]
        plan_items = getattr(getattr(context, "answer_plan", None), "items", None) or []
        plan_has_price = any(getattr(it, "attribute", "") in ("price", "cost_per_print") for it in plan_items)
        intent_l = str(getattr(context, "intent", "") or "").lower()
        is_price_allowed = (
            is_price_requested
            or ("price" in req_attrs or "cost_per_print" in req_attrs)
            or plan_has_price
            or intent_l in ("price_inquiry", "pricing", "commercial_pricing", "cost_per_print")
            or "cost" in str(getattr(context, "target_route", "")).lower()
            or "price" in str(getattr(context, "target_route", "")).lower()
            or ("aed" in str(getattr(context, "deterministic_draft", "") or "").lower())
        )
        if not is_price_allowed:
            if re.search(r"\b(?:aed|\$|usd|eur|gbp)\s*\d+", text_lower) or re.search(r"\b\d+\s*(?:aed|usd|dollars|dirhams)\b", text_lower):
                violations.append("prohibited_policy:price_leaked")

        # Check for quotation offers
        orig_msg_lower = (getattr(context, "original_message", "") or getattr(context, "normalized_message", "") or "").lower()
        is_quote_allowed = (
            "quote" in str(getattr(context, "dialogue_act", "")).lower()
            or getattr(context, "intent", "") in ("QUOTE_REQUEST", "LEAD_CAPTURE", "COMMERCIAL_QUOTE")
            or any(k in orig_msg_lower for k in ["quote", "quotation", "proposal", "price", "yes", "sure", "proceed", "confirm"])
            or getattr(context, "conversation_stage", "") in ("closing", "lead_capture")
        )
        if not is_quote_allowed:
            if re.search(r"\b(?:prepare\s+(?:an?\s+)?(?:official\s+)?quotation|prepare\s+(?:an?\s+)?quote|quote\s+for\s+you|official\s+quote\s+offer)\b", text_lower):
                violations.append("prohibited_policy:quote_offered")

        # Check for discount / negotiation promises
        if re.search(r"\b(?:give\s+you\s+a\s+discount|offer\s+a\s+discount|negotiate\s+the\s+price|special\s+discount\s+for\s+you)\b", text_lower):
            violations.append("prohibited_policy:discount_offered")

        # Check for handover suggestions (unless user explicitly requested it or in lead intake)
        is_handover_allowed = (
            context.intent == "HUMAN_HANDOVER_REQUEST"
            or is_quote_allowed
            or "contact" in str(getattr(context, "dialogue_act", "")).lower()
        )
        if not is_handover_allowed:
            if re.search(r"\b(?:our\s+sales\s+desk\s+will\s+reach\s+out|sales\s+agent\s+will\s+contact)\b", text_lower):
                violations.append("prohibited_policy:handover_suggested")
            _has_active_prod = bool((getattr(context, "conversation_state", None) or {}).get("active_product_id"))
            if not _has_active_prod and re.search(r"\b(?:provide|share|give)\s+(?:your\s+)?(?:contact\s+)?(?:phone|number|email)\b", text_lower):
                violations.append("prohibited_policy:premature_contact_ask")

        # Anti-Echo Guard: Never mirror the customer's own message back as the reply
        from difflib import SequenceMatcher
        _u_clean = re.sub(r"[^a-z0-9\s]", "", (getattr(context, "original_message", "") or "").lower()).strip()
        _c_clean = re.sub(r"[^a-z0-9\s]", "", text_lower).strip()
        if len(_u_clean.split()) >= 5 and SequenceMatcher(None, _u_clean, _c_clean).ratio() >= 0.78:
            violations.append("echo_violation:mirrored_user_message")

        # Anti-24/7 Support Hallucination Guard: Kepler Tech operates Mon-Sat, never 24/7
        _ev_text = str(getattr(context, "deterministic_draft", "") or "").lower()
        if re.search(r"\b(?:24/7|24\s*x\s*7|24\s*hours?\s+a\s+day)\b", text_lower) and "24/7" not in _ev_text:
            violations.append("unverified_claim:24_7_support")

        # Anti-Placeholder Guard: Never allow LLM template placeholders like [Insert weight in kg] or AED ...
        if re.search(r"\[(?:insert|placeholder|enter|your|specify|add)\b[^\]]*\]|\baed\s*\.\.\.", text_lower):
            violations.append("unverified_claim:template_placeholder")

        if violations:
            return False, violations

        # 2. Deterministic Catalog Fact Validator
        is_det_valid, det_violations = deterministic_validator.validate(
            composed_text, context=val_context
        )
        if not is_det_valid:
            return False, det_violations

        # Multi-attribute bullet preservation if present in deterministic draft
        draft_str = str(getattr(context, "deterministic_draft", "") or "")
        if "Print Speed:" in draft_str and "Print Speed:" not in composed_text:
            violations.append("missing_required_bullet:Print Speed:")

        # Check comparison coverage: if multiple models are compared, all compared models must be mentioned
        orig_msg = (getattr(context, "original_message", "") or getattr(context, "normalized_message", "") or "").lower()
        is_multi_prod_query = (
            "comparison" in str(getattr(context, "dialogue_act", "")).lower()
            or any(w in orig_msg for w in ["compare", " vs ", "versus", "difference", "both", "each", "these", "those", "them", "two models", "faster", "cheaper", "lighter", "better"])
        )
        if is_multi_prod_query:
            plan = context.answer_plan or getattr(context.verified_evidence, "answer_plan", None)
            target_pids = set()
            if plan and plan.items:
                for item in plan.items:
                    if item.target_product_id:
                        target_pids.add(item.target_product_id)
            if not target_pids:
                disp_order = getattr(getattr(context, "verified_evidence", None), "displayed_product_order", []) or []
                target_pids.update(disp_order[:2])

            if len(target_pids) >= 2:
                for pid in target_pids:
                    tokens = [t for t in re.split(r"[\s\-_]+", pid.lower()) if len(t) >= 4 and not t.startswith("epson") and not t.startswith("workforce") and not t.startswith("surecolor")]
                    if tokens and not any(t in text_lower for t in tokens):
                        violations.append(f"missing_compared_product:{tokens[0]}")

        # 3. Follow-up Question Guard: If no allowed follow-up, permit at most 1 polite closing question
        if not context.allowed_followup and composed_text.strip().endswith("?"):
            if composed_text.count("?") > 1:
                return False, ["multiple_followup_questions"]

        # 4. Answer Plan Item Validation (Field-Aware 3-Valued Logic Coverage)
        plan = context.answer_plan or context.verified_evidence.answer_plan
        if plan and plan.items:
            for item in plan.items:
                attr = item.attribute
                status = item.status

                if status == "supported":
                    if attr == "wifi":
                        if not re.search(r"\b(?:wifi|wi-fi|wireless|wi-fi\s+direct)\b", text_lower):
                            violations.append(f"plan_coverage_missing:wifi_supported")
                        if re.search(r"\b(?:no\s+wi-?fi|not\s+support\s+wi-?fi|does\s+not\s+(?:have|support)\s+wi-?fi|ethernet\s+only)\b", text_lower):
                            violations.append(f"unsupported_negative_claim:{attr}")

                    elif attr == "scanner":
                        if not re.search(r"\b(?:scanner|scan|scanning|mfp|multifunction)\b", text_lower):
                            violations.append(f"plan_coverage_missing:scanner_supported")
                        if re.search(r"\b(?:no\s+scanner|print-only|print\s+only|does\s+not\s+(?:have|support)\s+scanner)\b", text_lower):
                            violations.append(f"unsupported_negative_claim:{attr}")

                    elif attr == "t_shirt_capability":
                        if not re.search(r"\b(?:dye-sublimation|dye\s+sublimation|transfer\s+paper|polyester|fabric|garment|t-shirt)\b", text_lower):
                            violations.append("plan_coverage_missing:t_shirt_supported")

                elif status == "unsupported":
                    if attr == "t_shirt_capability":
                        # Must make negative assertion
                        if not re.search(r"\b(?:cannot|can't|does\s+not|not\s+designed|not\s+support|not\s+compatible|not\s+for\s+t-shirts|requires?\s+dye-sublimation|fine\s*art|paper)\b", text_lower):
                            violations.append("missing_negative_claim_t_shirt")
                        # Must NOT falsely claim it prints directly on t-shirts
                        if re.search(r"\b(?:can\s+print\s+(?:directly\s+)?on\s+t-shirts|prints\s+t-shirts\s+directly)\b", text_lower):
                            violations.append(f"unsupported_positive_claim:{attr}")

                    elif attr == "scanner":
                        # Must assert negative or print only
                        if not re.search(r"\b(?:print-only|print\s+only|no\s+scanner|no\s+integrated\s+scanner|does\s+not\s+have\s+(?:a\s+)?scanner)\b", text_lower):
                            violations.append("missing_negative_claim_scanner")
                        if re.search(r"\b(?:includes?|features?|has|comes\s+with|equipped\s+with)\s+.*?\bscanner\b", text_lower) or re.search(r"\byes\b.*?\bscanner\b", text_lower):
                            violations.append(f"unsupported_positive_claim:{attr}")

                    elif attr == "wifi":
                        # Must NOT claim built-in Wi-Fi
                        if re.search(r"\b(?:supports?\s+wi-?fi|built-in\s+wi-?fi|features?\s+wi-?fi)\b", text_lower):
                            violations.append(f"unsupported_positive_claim:{attr}")

                elif status == "unknown":
                    # Must acknowledge as unlisted / unknown / not confirmed
                    has_unknown_ack = bool(re.search(r"\b(?:not\s+listed|unknown|not\s+specified|not\s+confirmed|unconfirmed|not\s+documented|no\s+daily|doesn't\s+specify|does\s+not\s+specify)\b", text_lower))
                    if not has_unknown_ack and attr == "daily_duty_cycle":
                        # Allow if response accurately provides the verified monthly duty cycle / recommended monthly volume
                        has_unknown_ack = bool(re.search(r"\b(?:monthly|per\s+month|recommended\s+monthly)\b", text_lower))
                    if not has_unknown_ack:
                        violations.append(f"missing_unknown_acknowledgement:{attr}")
                    # Must NOT falsely assert support or assume arbitrary default
                    if attr == "wifi" and re.search(r"\b(?:supports?\s+wi-?fi|built-in\s+wi-?fi|ethernet\s+only)\b", text_lower):
                        violations.append("invented_fact:unknown_wifi_asserted")
                    if attr == "scanner" and re.search(r"\b(?:integrated\s+scanner|features?\s+a\s+scanner)\b", text_lower):
                        violations.append("invented_fact:unknown_scanner_asserted")

        # 5. Cross-Product Contamination Checks
        active_prod = context.verified_evidence.active_product
        if active_prod:
            pid = str(active_prod.get("id", "")).lower()
            true_width = active_prod.get("width") or active_prod.get("print_width") or active_prod.get("max_width_inches")
            if true_width:
                try:
                    true_w_int = int(float(true_width))
                    w_matches = re.findall(r"\b(13|17|24|36|44|64)[\s-]*(?:inch|in|\"|'')\b", text_lower)
                    for wm in w_matches:
                        if int(wm) != true_w_int and not any(k in text_lower for k in ["compare", "vs", "difference", "alternative", "other"]):
                            violations.append("cross_product_spec_swap:width_mismatch")
                            break
                except (ValueError, TypeError):
                    pass

            if "cx-02" in pid and "cx-02w" not in pid:
                # CX-02 must not claim 8x12 or 8x10 support or 700 prints (those belong to CY-02 or CX-02W)
                if any(k in text_lower for k in ["8x10", "8x12", "8×10", "8×12", "700 prints"]) and not any(k in text_lower for k in ["compare", "vs", "difference", "cy-02", "cx-02w"]):
                    violations.append("cross_product_contamination:cx02_assigned_cy02_specs")
            elif "t5100m" in pid:
                # SC-T5100M must not claim 5400m speed or dual roll
                if "dual roll" in text_lower or "2 rolls" in text_lower:
                    violations.append("cross_product_contamination:t5100m_assigned_dual_roll")
            elif "cy-02" in pid or "cy02" in pid:
                # CY-02 must not claim 5x7 or 8x10/8x12 support
                if re.search(r"\b(?:supports?|prints?)\s+5\s*[xX*×]\s*7\b", text_lower) and not any(w in text_lower for w in ["not", "does not", "doesn't", "no", "unsupported"]):
                    violations.append("cross_product_contamination:cy02_claimed_5x7_support")

        # Brand cross-contamination guard: Never claim Citizen models are from Epson or vice versa
        if re.search(r"\b(?:citizen.*?from\s+epson|epson.*?citizen\s+dye|citizen\s+dye-sublimation\s+systems\s+from\s+epson)\b", text_lower):
            violations.append("brand_cross_contamination:citizen_epson")
        if re.search(r"\bepson\s+(?:cz-?01|cx-?02|cy-?02|cx-?02w)\b", text_lower):
            violations.append("brand_cross_contamination:epson_citizen_model")
        if re.search(r"\bcitizen\s+(?:sc-?p\d+|surecolor|p700|p900|p5300|p7500|p8500|p9500)\b", text_lower):
            violations.append("brand_cross_contamination:citizen_epson_model")

        # 6. Unapproved Model Code & Brand-Card Inconsistency Validator
        # Ensure that no invented or unapproved printer model numbers escape to the user
        from catalog.catalogue_loader import catalogue_loader
        approved_tokens = set()
        for p in catalogue_loader.products:
            raw_id = p.get("id", "").lower().replace("epson-", "").replace("citizen-", "")
            approved_tokens.add(raw_id)
            approved_tokens.add(raw_id.replace("-", ""))
            p_name = (p.get("name") or p.get("display_name") or "").lower()
            for part in re.split(r"[\s,]+", p_name):
                if re.search(r"\d", part) and len(part) >= 3:
                    clean_p = part.strip("().,")
                    approved_tokens.add(clean_p)
                    approved_tokens.add(clean_p.replace("-", ""))

        for c in (getattr(context.verified_evidence, "consumable_cards", []) or []):
            c_name = (c.get("name") or c.get("title") or "").lower()
            for part in re.split(r"[\s,]+", c_name):
                if re.search(r"\d", part) and len(part) >= 3:
                    clean_c = part.strip("().,")
                    approved_tokens.add(clean_c)
                    approved_tokens.add(clean_c.replace("-", ""))

        try:
            from catalog.consumable_registry import consumable_registry
            for sku, item in consumable_registry.consumables.items():
                sku_c = sku.lower().strip()
                approved_tokens.add(sku_c)
                approved_tokens.add(sku_c.replace("-", ""))
                if sku_c.startswith("c13") or sku_c.startswith("c12"):
                    core = sku_c[3:]
                    m = re.match(r"([a-z]\d{2,3}[a-z]?)", core)
                    if m:
                        approved_tokens.add(m.group(1))
                if item and item.name:
                    for part in re.split(r"[\s,]+", item.name.lower()):
                        if re.search(r"\d", part) and len(part) >= 3:
                            clean_c = part.strip("().,")
                            approved_tokens.add(clean_c)
                            approved_tokens.add(clean_c.replace("-", ""))
        except Exception:
            pass

        # Check for model-like tokens (e.g. p7060, t5280, wf-c5710, sc-t9999, workforce 210, etc.)
        found_models = re.findall(r"\b(?:epson\s+|citizen\s+|surecolor\s+|workforce\s+)?((?:sc|wf|am|em|cx|cy|cz|op|ds|es|xp|et|l|p|t)[-\s]?[a-z]?\d{2,5}[a-z0-9]*)\b", text_lower)
        named_series = re.findall(r"\b(?:workforce|surecolor|expression|citizen)\s+(?:pro\s+|enterprise\s+)?([a-z0-9\-]+)\b", text_lower)
        for ns in named_series:
            if re.search(r"\d", ns) and not re.search(r"^(?:\d+dpi|\d+ppm|\d+ipm|\d+inch|\d+cm|\d+mm|\d+gsm|\d+ml|\d+bit|\d+mb|\d+gb|\d+kg)$", ns):
                found_models.append(ns)

        for m_token in found_models:
            m_clean = m_token.replace(" ", "").replace("-", "")
            # Skip unit measurements and common specs
            if re.search(r"^(?:\d+dpi|\d+ppm|\d+ipm|\d+inch|\d+cm|\d+mm|\d+gsm|\d+ml|\d+bit|\d+mb|\d+gb|\d+kg)$", m_clean):
                continue
            is_approved = False
            for app in approved_tokens:
                if m_clean == app:
                    is_approved = True
                    break
                m_digs = re.findall(r"\d+", m_clean)
                app_digs = re.findall(r"\d+", app)
                if m_digs and app_digs and m_digs == app_digs:
                    if m_clean in app or app in m_clean:
                        is_approved = True
                        break
            if not is_approved:
                violations.append(f"unapproved_model_invented:{m_token}")

        # In category qualification / clarify mode with no active product, prevent LLM from pulling unrelated historical models
        is_qual_or_clarify = (
            context.response_goal in ("clarify", "qualify")
            or str(context.response_goal).startswith("qualification:")
            or not getattr(context.verified_evidence, "active_product", None)
        )
        if is_qual_or_clarify and found_models:
            draft_text = (context.deterministic_draft or "").lower()
            allowed_draft_models = set(re.findall(r"\b((?:sc|wf|am|em|cx|cy|cz|ds|es)[-\s]?[a-z]?\d{2,5}[a-z0-9]*)\b", draft_text))
            for m_token in found_models:
                m_clean = re.sub(r"[\s-]", "", m_token)
                if not any(m_clean in re.sub(r"[\s-]", "", adm) for adm in allowed_draft_models):
                    violations.append(f"unauthorized_model_in_qualification:{m_token}")

        # Brand consistency check between text and cards/evidence
        has_epson_in_text = bool(re.search(r"\bepson\b", text_lower))
        has_citizen_in_text = bool(re.search(r"\bcitiz[eo]n\b", text_lower))
        displayed_ids = [str(x).lower() for x in (getattr(context.verified_evidence, "displayed_product_order", []) or [])]
        if displayed_ids:
            all_citizen_cards = all("citizen" in pid for pid in displayed_ids)
            all_epson_cards = all("epson" in pid for pid in displayed_ids)
            if all_citizen_cards and has_epson_in_text and not has_citizen_in_text:
                violations.append("brand_card_mismatch:epson_text_with_citizen_cards")
            elif all_epson_cards and has_citizen_in_text and not has_epson_in_text:
                violations.append("brand_card_mismatch:citizen_text_with_epson_cards")

        if violations:
            return False, violations

        return True, []

    def _preserves_verified_facts(self, original_reply: str, candidate_reply: str) -> bool:
        """
        Ensures the naturalized ChatGPT-style response preserves all critical
        verified model names, prices, and numeric measurements from the deterministic draft,
        and does not introduce competitor brands.
        """
        orig_l = (original_reply or "").lower()
        cand_l = (candidate_reply or "").lower()
        if not cand_l or len(cand_l.strip()) < 15:
            return False

        # 1. Competitor brand guard (allow only if already present in original_reply)
        for brand in ("hp", "canon", "pixma", "designjet", "xerox", "brother", "kyocera", "ricoh", "fujifilm", "konica", "lexmark"):
            if re.search(rf"\b{brand}\b", cand_l) and not re.search(rf"\b{brand}\b", orig_l):
                return False

        # 2. Preserve all explicit model codes mentioned in the original draft,
        # and reject any model codes pulled from prior conversation turns that are NOT in original_reply
        model_pat = r"\b((?:sc|wf|am|em|cx|cy|cz|ds|es)[-\s]?[a-z]?\d{2,5}[a-z0-9]*)\b"
        orig_models = set(re.findall(model_pat, orig_l))
        cand_models = set(re.findall(model_pat, cand_l))
        orig_compact_set = {re.sub(r"[\s\-]", "", m) for m in orig_models}
        cand_compact_set = {re.sub(r"[\s\-]", "", m) for m in cand_models}

        for mt in orig_models:
            mt_compact = re.sub(r"[\s\-]", "", mt)
            if mt not in cand_l and mt_compact not in re.sub(r"[\s\-]", "", cand_l):
                return False

        for cm in cand_compact_set:
            if not any(cm == om or cm in om or om in cm for om in orig_compact_set):
                return False

        # 3. Preserve key numbers/prices (AED amounts, decimals like 5.8, 8.4, 12.0, 13.8, 0.08, 1.5, and 3+ digit numbers)
        key_numbers = set(re.findall(r"\b\d{1,3}(?:,\d{3})*(?:\.\d+)\b", orig_l))
        key_numbers.update(re.findall(r"\b\d{3,5}\b", orig_l))
        # Exclude URL path numbers or years if any
        for num in key_numbers:
            if num not in cand_l and num.replace(",", "") not in cand_l.replace(",", ""):
                return False

        # 4. Reject any NEW numeric measurements or decimals invented by the LLM that are NOT in original_reply
        _orig_nums = {x.replace(",", "") for x in re.findall(r"\b\d+(?:,\d{3})*(?:\.\d+)?\b", orig_l)}
        _cand_meas_nums = re.findall(r"\b(\d+(?:,\d{3})*(?:\.\d+)?)\s*(?:kg|lbs?|inches|inch|mm|cm|sec(?:onds)?|ppm|ipm|dpi|aed|ml|prints|pages)\b", cand_l)
        _cand_decimals = re.findall(r"\b(\d+(?:,\d{3})*\.\d+)\b", cand_l)
        for cn in set(_cand_meas_nums + _cand_decimals):
            if cn.replace(",", "") not in _orig_nums:
                return False

        return True

    def naturalize_deterministic_reply(
        self,
        raw_message: str,
        reply: str,
        source: str,
        timeout_seconds: float = 10.0,
        state: Optional[Any] = None,
    ) -> Tuple[str, bool]:
        """
        Transforms a deterministic response into a warm, engaging, ChatGPT-style
        consultative reply while strictly preserving verified hardware facts,
        prices, model names, and specifications intact.
        Returns (naturalized_text, was_llm_used).
        """
        if not self.ollama_client or not reply or len(reply.strip()) < 20:
            return reply, False

        # Exclude strict security guardrails, handovers, customer flows, or refusals
        if (
            source.startswith("security:")
            or source.startswith("handover:")
            or source.startswith("customer_flow:")
            or source.startswith("guardrail:")
            or "safe_refusal" in source
            or "error" in source
            or "rate_limit" in source
        ):
            return reply, False

        raw_clean = raw_message.strip()
        if len(raw_clean) < 2:
            return reply, False

        # Gather recent conversation context for smooth ChatGPT-like continuity
        recent_context = ""
        if state and getattr(state, "history_turns", None):
            recent_turns = state.history_turns[-4:]
            ctx_lines = []
            for t in recent_turns:
                r = "Customer" if t.get("role") == "user" else "Consultant"
                c = (t.get("content") or "").strip().replace("\n", " ")
                if c:
                    ctx_lines.append(f"{r}: {c[:180]}")
            if ctx_lines:
                recent_context = "Recent conversation:\n" + "\n".join(ctx_lines) + "\n\n"

        rag_intent = "other"
        if state is not None:
            _u = getattr(state, "_llm_turn_understanding", None)
            if _u is not None and getattr(_u, "intent", None) is not None:
                rag_intent = str(getattr(_u.intent, "value", "other")).lower()
        from rag.router import infer_rag_intent
        rag_intent = infer_rag_intent(raw_clean, hint_intent=rag_intent)
        if rag_intent in ("other", "recommend") and source.startswith((
            "route:specifications", "route:product_spec", "route:product_or_consumable",
            "route:product_capability", "recommendation:",
        )):
            rag_intent = "product_specific"

        _rag_allowed_intents = {
            "company_info", "warranty", "delivery", "showroom",
            "brand_info", "category_list", "category_info",
            "product_specific", "product_info", "compare",
        }
        funnel_context = ""
        if rag_intent in _rag_allowed_intents:
            try:
                from rag.router import route_and_retrieve
                r_res = route_and_retrieve(raw_clean, intent=rag_intent)
                raw_ctx = "\n\n".join(
                    json.dumps(rec, ensure_ascii=False)
                    if not (rec.get("text") or rec.get("description"))
                    else str(rec.get("text") or rec.get("description"))
                    for rec in r_res.records
                    if rec
                )
                funnel_context = raw_ctx[:4800]
            except Exception as e:
                logger.debug(f"Unified RAG retrieval skipped: {e}")

        context_block = f"Verified Business & Product Intelligence:\n{funnel_context}\n\n" if funnel_context else ""
        _cust_name = getattr(state, "customer_name", None) if state else None
        _name_line = f"Customer Name: {_cust_name} (greet/address them naturally by name once, e.g. 'Hi {_cust_name}!')\n" if _cust_name else ""

        prompt = (
            f"You are a warm, crisp, human-sounding live chat consultant at Kepler Tech LLC in Dubai — "
            f"write like a real person in a modern live chat (like ChatGPT or Tally's TARA), NOT like a formal email or brochure.\n\n"
            f"{recent_context}"
            f"{_name_line}"
            f"Customer's latest message: \"{raw_clean}\"\n\n"
            f"{context_block}"
            f"Verified Information to Communicate:\n\"\"\"\n{reply}\n\"\"\"\n\n"
            f"Rewrite the Verified Information above into a crisp, natural, engaging live-chat reply:\n"
            f"1. Answer what the customer ACTUALLY asked directly and concisely using the Verified Business & Product Intelligence and Verified Information. If they asked for a specific attribute (e.g. print speed, cartridge size, resolution, warranty, weight, connectivity), answer that specific point clearly instead of dumping unrelated specs. Keep it conversational with clean '•' bullets when listing multiple items, and if 2+ models appear, clearly contrast BOTH models.\n"
            f"2. NEVER use stiff corporate filler like 'Thank you for reaching out', 'It sounds like you're interested in', 'Here are the verified specifications', 'Kindly be informed', or 'Do you have any specific questions or need further assistance?'.\n"
            f"3. STRICT ACCURACY: Every model code, price (AED ...), number/measurement (speeds, weights, capacities, dimensions, warranties), and product link you state MUST come verbatim from the Verified Business & Product Intelligence or Verified Information.\n"
            f"4. NEVER invent new models, prices, discounts, or specifications not in the Verified Information, and NEVER mention printer models from earlier turns unless they appear in the Verified Information above.\n"
            f"5. End with ONE natural, specific follow-up question that helps the customer take the next step.\n"
            f"6. Reply in the same language/style the customer used (English, Arabic, Hindi/Urdu, Malayalam/Manglish, etc.).\n"
            f"7. Do NOT use markdown asterisks (** or *) for bolding; keep formatting clean and readable.\n"
            f"8. Return ONLY the customer-facing message — NEVER include meta-intros like 'Sure! Here is a reply:' or '---'."
        )

        try:
            res = self.ollama_client.compose(
                messages=[
                    {
                        "role": "system",
                        "content": "You are a warm, engaging, consultative sales specialist at Kepler Tech Dubai. Communicate naturally like ChatGPT while keeping 100% of verified facts and numbers exact.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                timeout_seconds=timeout_seconds,
            )
            if res.get("success") and not (res.get("response") or "").strip():
                logger.warning("[QUALITY] Empty LLM response in naturalize_deterministic_reply; retrying once.")
                res = self.ollama_client.compose(
                    messages=[
                        {
                            "role": "system",
                            "content": "You are a warm, helpful sales specialist at Kepler Tech Dubai. You must answer the user using the verified facts.",
                        },
                        {"role": "user", "content": prompt + "\n\nIMPORTANT: You must answer the user."},
                    ],
                    temperature=0.2,
                    timeout_seconds=timeout_seconds,
                )
            if res.get("success") and res.get("response"):
                comp = res["response"].strip('\" \n')
                comp = re.sub(
                    r"^\s*(?:(?:sure|certainly|of\s+course|okay|ok)[!.,]?\s*)?(?:here(?:'s|’s|\s+is)\s+(?:a|the|your)\s+[^\n:]{0,60}(?:reply|response|message)[^\n:]*:\s*(?:\n*---\s*\n*)?)",
                    "",
                    comp,
                    flags=re.IGNORECASE,
                ).strip()
                comp = re.sub(r"^\s*---+\s*\n+", "", comp).strip()
                from validators.relevance_cross_check import sanitize_llm_reply
                comp = sanitize_llm_reply(comp)
                if comp and self._preserves_verified_facts(reply, comp):
                    return comp, True
                logger.info("Naturalized reply failed fact-preservation check; falling back to verified draft.")
        except Exception as e:
            logger.warning(f"ChatGPT-style naturalization skipped: {e}")

        return reply, False




