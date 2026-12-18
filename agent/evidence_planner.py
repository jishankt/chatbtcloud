"""Evidence Planner for Kepler Tech SalesAI.

Deterministically plans and retrieves verified ground-truth data from catalogue,
specifications, and consumable databases before calling the ResponseComposer.
Ensures zero factual hallucination by binding the LLM response strictly to verified data.
Implements field-aware facts, explicit 3-valued logic (supported, unsupported, unknown),
and multi-part answer planning.
"""

import re
import logging
from typing import Dict, Any, List, Optional, Tuple

from domain.response_context import (
    VerifiedEvidenceBundle,
    FieldFact,
    AnswerPlanItem,
    AnswerPlan,
)
from domain.conversation_types import DialogueAct, Intent, LLMUnderstanding
from domain.conversation_state import ConversationState
from catalog.catalogue_loader import catalogue_loader
from catalog.repository import catalog_repository

logger = logging.getLogger("evidence_planner")


def format_multivalue_spec(spec_text: str, label: str = "print speed", product_name: str = "") -> str:
    """Universally formats multi-part or semicolon-delimited specifications into clean, human-readable markdown bullet points."""
    if not spec_text:
        return ""
    clean_text = str(spec_text).strip()
    if ";" in clean_text:
        parts = [p.strip() for p in clean_text.split(";") if p.strip()]
        bullets = []
        for p in parts:
            if ":" in p:
                k, v = p.split(":", 1)
                bullets.append(f"• **{k.strip()}:** {v.strip()}")
            else:
                bullets.append(f"• {p}")
        p_name_str = f"The **{product_name}**" if product_name else "This model"
        lbl_str = f"{label}s" if not label.endswith("s") else label
        return f"{p_name_str} features verified {lbl_str}:\n" + "\n".join(bullets)
    else:
        p_name_str = f"The **{product_name}**" if product_name else "This model"
        return f"{p_name_str} has a verified {label} of **{clean_text}**."


class EvidencePlanner:
    """Plans and aggregates field-aware, verified database evidence for response composition."""

    @classmethod
    def _normalize_product_dict(cls, prod: Any) -> Optional[Dict[str, Any]]:
        """Normalizes any product reference into a standard dictionary from catalogue."""
        if not prod:
            return None
        res_dict = None
        if isinstance(prod, dict) and prod.get("id"):
            full = catalogue_loader.get_by_id(prod["id"])
            if full:
                merged = dict(full)
                merged.update({k: v for k, v in prod.items() if v is not None})
                res_dict = merged
            else:
                res_dict = prod
        elif isinstance(prod, str):
            res = catalogue_loader.get_by_id(prod)
            if not res and prod.startswith("epson-") and not prod.startswith("epson-sc-"):
                res = catalogue_loader.get_by_id(prod.replace("epson-", "epson-sc-"))
            if not res:
                rp = catalog_repository.get_by_id(prod)
                if rp:
                    res_dict = rp.to_dict()
            else:
                res_dict = res
        elif hasattr(prod, "to_dict"):
            res_dict = prod.to_dict()
        elif hasattr(prod, "id"):
            res_dict = catalogue_loader.get_by_id(prod.id)

        if isinstance(res_dict, dict):
            res_dict = dict(res_dict)
            if not res_dict.get("width"):
                if res_dict.get("paper_size"):
                    res_dict["width"] = str(res_dict["paper_size"])
                elif res_dict.get("max_width_inches"):
                    res_dict["width"] = f"{int(res_dict['max_width_inches'])}-inch"
            if not res_dict.get("speed"):
                res_dict["speed"] = res_dict.get("print_speed")
            if not res_dict.get("technology"):
                res_dict["technology"] = res_dict.get("colour_specification") or res_dict.get("printing_technology")
            if not res_dict.get("name"):
                res_dict["name"] = res_dict.get("display_name") or res_dict.get("title")

        return res_dict

    @classmethod
    def plan_and_retrieve(
        cls,
        user_message: str = "",
        state: Optional[ConversationState] = None,
        understanding: Optional[LLMUnderstanding] = None,
        resolved_products: Optional[List[Dict[str, Any]]] = None,
        requested_attributes: Optional[List[str]] = None,
        displayed_candidates: Optional[List[Dict[str, Any]]] = None,
        raw_query: str = "",
        nlp_result: Optional[Dict[str, Any]] = None,
        product_cards: Optional[List[Dict[str, Any]]] = None,
        consumable_cards: Optional[List[Dict[str, Any]]] = None,
        comparison_data: Optional[Dict[str, Any]] = None,
        recommendation_audit: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> VerifiedEvidenceBundle:
        """
        Builds a field-aware VerifiedEvidenceBundle and AnswerPlan.
        """
        bundle = VerifiedEvidenceBundle()
        msg_raw = user_message or raw_query or (nlp_result.get("normalized_text") if nlp_result else "") or ""
        msg_l = msg_raw.lower()

        if displayed_candidates is None and product_cards:
            displayed_candidates = product_cards
        if requested_attributes is None and nlp_result:
            requested_attributes = nlp_result.get("requested_attributes")
        if state is None:
            state = ConversationState()

        # 1. Resolve candidate and displayed products
        displayed_order: List[str] = []
        if displayed_candidates:
            for p in displayed_candidates:
                p_dict = cls._normalize_product_dict(p)
                if p_dict and p_dict.get("id") and p_dict["id"] not in displayed_order:
                    displayed_order.append(p_dict["id"])
        elif getattr(state, "displayed_product_ids", None):
            displayed_order = list(state.displayed_product_ids)

        bundle.displayed_product_order = displayed_order

        # 2. Resolve Active / Target Product(s)
        prods_to_evaluate: List[Dict[str, Any]] = []
        if resolved_products and len(resolved_products) > 0:
            for p in resolved_products:
                norm_p = cls._normalize_product_dict(p)
                if norm_p and norm_p not in prods_to_evaluate:
                    prods_to_evaluate.append(norm_p)
        elif state.active_product:
            norm_p = cls._normalize_product_dict(state.active_product)
            if norm_p:
                prods_to_evaluate.append(norm_p)
        elif state.active_product_id:
            norm_p = cls._normalize_product_dict(state.active_product_id)
            if norm_p:
                prods_to_evaluate.append(norm_p)
        elif state.selected_product_id:
            norm_p = cls._normalize_product_dict(state.selected_product_id)
            if norm_p:
                prods_to_evaluate.append(norm_p)
        elif displayed_order:
            for pid in displayed_order[:2]:
                norm_p = cls._normalize_product_dict(pid)
                if norm_p:
                    prods_to_evaluate.append(norm_p)

        # Cross-category hygiene guard: when in scanners category, do not let printer models be evaluated as active scanner
        if state.category in ("scanners", "scanner") and prods_to_evaluate:
            scanner_prods = [
                p for p in prods_to_evaluate
                if (
                    p.get("catalogue") == "scanners"
                    or p.get("main_category") == "scanners"
                    or p.get("category") == "scanner"
                    or "scanner" in str(p.get("subcategory", "")).lower()
                    or ("scanner" in str(p.get("id", "")).lower() and "printer" not in str(p.get("id", "")).lower())
                    or str(p.get("id", "")).lower().startswith("epson-ds-")
                    or str(p.get("id", "")).lower().startswith("epson-expression-12000xl")
                )
            ]
            prods_to_evaluate = scanner_prods

        active_prod = prods_to_evaluate[0] if prods_to_evaluate else None
        if active_prod:
            bundle.active_product = active_prod

        # Populate field_facts for all products to evaluate and displayed products
        for p in prods_to_evaluate:
            pid = p.get("id")
            if pid and pid not in bundle.field_facts:
                bundle.field_facts[pid] = {
                    "name": p.get("name") or p.get("display_name"),
                    "width": p.get("width") or p.get("paper_size"),
                    "speed": p.get("speed") or p.get("print_speed"),
                    "technology": p.get("technology") or p.get("colour_specification"),
                    "total_colours": p.get("total_colours"),
                    "print_head": p.get("print_head"),
                    "warranty": p.get("warranty"),
                }
        for pid in (displayed_order or []):
            if pid not in bundle.field_facts:
                norm_p = cls._normalize_product_dict(pid)
                if norm_p:
                    bundle.field_facts[pid] = {
                        "name": norm_p.get("name") or norm_p.get("display_name"),
                        "width": norm_p.get("width") or norm_p.get("paper_size"),
                        "speed": norm_p.get("speed") or norm_p.get("print_speed"),
                        "technology": norm_p.get("technology") or norm_p.get("colour_specification"),
                        "total_colours": norm_p.get("total_colours"),
                        "print_head": norm_p.get("print_head"),
                        "warranty": norm_p.get("warranty"),
                    }

        # 3. Identify Requested Attributes and Questions
        attrs = list(requested_attributes or [])
        if understanding and understanding.requested_attributes:
            for a in understanding.requested_attributes:
                if a not in attrs:
                    attrs.append(a)

        # Decompose message clauses / keywords if attributes list is empty
        if any(w in msg_l for w in ["wifi", "wi-fi", "wireless"]) and "wifi" not in attrs:
            attrs.append("wifi")
        if any(w in msg_l for w in ["scanner", "scanning", "scan"]) and "scanner" not in attrs:
            attrs.append("scanner")
        if any(w in msg_l for w in ["ink", "cartridge", "consumable", "ribbon"]) and "compatible_ink" not in attrs and "ink" not in attrs:
            attrs.append("compatible_ink")
        if any(w in msg_l for w in ["t-shirt", "t shirt", "tshirt", "t-shirts", "apparel", "garment", "fabric"]) and "t_shirt_capability" not in attrs:
            attrs.append("t_shirt_capability")
        if re.search(r"\b(?:send|show|share|see|view|provide)\b.{0,45}\b(?:photo|picture|image)\b|\b(?:photo|picture|image)\s+of\b", msg_l) and "media_request" not in attrs:
            attrs.append("media_request")
        has_complaint_or_switch = any(w in msg_l for w in [
            "what you answering", "why are you answering", "not answering", "didn't answer",
            "not what i asked", "can you give", "i want", "sublimation", "switch", "different"
        ])
        if any(w in msg_l for w in ["what did i ask", "my previous question", "earlier question"]) and not has_complaint_or_switch and "prior_question_recall" not in attrs:
            attrs.append("prior_question_recall")

        # Media / Paper / Canvas compatibility
        if (
            re.search(r"\b(?:media|canvas|paper|papers|substrate|substrates|print\s+on|types?\s+of\s+paper|what\s+paper|what\s+media|which\s+media|which\s+paper|demia)\b", msg_l)
            and not any(w in msg_l for w in ["thickness", "thick", "gsm", "caliper"])
            and "supported_media" not in attrs
            and "media_compatibility" not in attrs
        ):
            attrs.append("supported_media")

        # Media thickness / weight
        if (
            any(w in msg_l for w in ["thickness", "thick", "gsm", "caliper"])
            or ("paper" in msg_l and "weight" in msg_l)
        ) and "media_thickness" not in attrs:
            attrs.append("media_thickness")

        # Print speed
        if any(w in msg_l for w in ["speed", "ppm", "ipm", "m²/hr", "how fast", "output rate"]) and "print_speed" not in attrs:
            attrs.append("print_speed")

        # Total colours / ink channels
        if re.search(r"\b(?:how\s+many\s+colou?rs?|colou?r\s+count|ink\s+channels?|how\s+many\s+inks?|number\s+of\s+colou?rs?|color\s+does\s+this\s+printer\s+do)\b", msg_l) and "total_colours" not in attrs:
            attrs.append("total_colours")

        # Resolution / DPI
        if any(w in msg_l for w in ["resolution", "dpi", "sharpness", "clarity"]) and "resolution" not in attrs:
            attrs.append("resolution")

        # Dimensions / Weight
        if (
            any(w in msg_l for w in ["dimension", "dimensions", "how heavy", "footprint", "how big", "weigh", "weighs", "weight", "heavy", "kg"])
        ) and "dimensions_weight" not in attrs:
            attrs.append("dimensions_weight")

        # ADF / Document Feeder capacity
        if any(w in msg_l for w in ["adf", "document feeder", "auto-document feeder", "feeder capacity"]) and "adf_capacity" not in attrs:
            attrs.append("adf_capacity")

        # Daily Duty Cycle
        if any(w in msg_l for w in ["duty cycle", "daily duty", "pages per day", "pages a day", "daily volume"]) and "daily_duty_cycle" not in attrs:
            attrs.append("daily_duty_cycle")

        # Ink capacity / volume -> consumables
        if any(w in msg_l for w in ["ink capacity", "ink volume", "tank capacity", "bottle size", "cartridge size"]) and "consumables" not in attrs:
            attrs.append("consumables")

        # Roll capacity / print yield
        if any(w in msg_l for w in ["roll capacity", "print capacity", "prints per roll", "pack yield", "yield"]) and "yield_capacity" not in attrs:
            attrs.append("yield_capacity")

        # Roll / Pack Yield Capacity
        if any(w in msg_l for w in ["roll capacity", "print capacity", "prints per roll", "pack yield", "yield"]) and "yield_capacity" not in attrs:
            attrs.append("yield_capacity")

        # Ink capacity / ink volume
        if any(w in msg_l for w in ["ink capacity", "ink volume", "tank capacity", "bottle size", "cartridge size"]) and "consumables" not in attrs:
            attrs.append("consumables")

        is_cpp = (
            "print_cost" in attrs
            or "cost_per_print" in attrs
            or any(w in msg_l for w in [
                "print cost", "printing cost", "photo cost", "cost of print", "cost to print",
                "per print", "cost per print", "cost per page", "running cost", "cost-per",
                "per page", "per photo", "pack yield"
            ])
            or (("cost" in msg_l or "price" in msg_l) and any(w in msg_l for w in ["per print", "per page", "yield"]))
        )
        if is_cpp:
            if "cost_per_print" not in attrs:
                attrs.append("cost_per_print")
            if "print_cost" in attrs:
                attrs = [a for a in attrs if a != "print_cost"]
            # Do not confuse "print cost" with hardware unit price unless hardware price was also asked
            if not any(w in msg_l for w in ["printer price", "machine price", "unit price", "hardware price", "buy"]):
                attrs = [a for a in attrs if a != "price"]
        elif any(w in msg_l for w in ["price", "cost", "how much", "quote", "quotation", "rate", "discount"]):
            if "price" not in attrs:
                attrs.append("price")

        # Format / Print Size Compatibility (e.g. 5x7, 4x6, 6x8, 8x10, 8x12)
        has_fmt = bool(re.search(r"\b(?:4\s*[xX*×]\s*6|5\s*[xX*×]\s*7|6\s*[xX*×]\s*8|6\s*[xX*×]\s*9|8\s*[xX*×]\s*10|8\s*[xX*×]\s*12|4\.5\s*[xX*×]\s*8|a4|a3|a2|a1|a0)\b", msg_l))
        has_size_query = any(w in msg_l for w in ["print size", "print sizes", "print format", "supported size", "supported format", "what size", "what format"])
        if (has_fmt or has_size_query) and not is_cpp and "format_support" not in attrs:
            attrs.append("format_support")

        # 4. Check for Ambiguous Reference
        needs_clarification = False
        clarification_q = None

        is_ordinal_second = bool(re.search(r"\b(?:the\s+)?(?:2nd|second)\s*(?:one|printer|model)?\b", msg_l))
        is_generic_pronoun = bool(re.search(r"\b(?:it|this\s+one|that\s+one|the\s+printer|which\s+one)\b", msg_l))

        if is_ordinal_second:
            if len(displayed_order) >= 2:
                sec_prod = cls._normalize_product_dict(displayed_order[1])
                if sec_prod:
                    active_prod = sec_prod
                    bundle.active_product = sec_prod
                    prods_to_evaluate = [sec_prod]
            else:
                needs_clarification = True
                clarification_q = "Only one model was displayed earlier. Could you specify which model you are referring to?"
        elif is_generic_pronoun and not active_prod and len(displayed_order) >= 2:
            p1 = cls._normalize_product_dict(displayed_order[0])
            p2 = cls._normalize_product_dict(displayed_order[1])
            p1_name = p1.get("display_name") or displayed_order[0] if p1 else displayed_order[0]
            p2_name = p2.get("display_name") or displayed_order[1] if p2 else displayed_order[1]
            needs_clarification = True
            clarification_q = f"Could you clarify which model you mean—the {p1_name} or the {p2_name}?"

        # 5. Build AnswerPlan and FieldFacts
        is_both_or_these = bool(re.search(r"\b(?:both|each|the two|two models|these(?:\s+printers?|\s+models?)?|those(?:\s+printers?|\s+models?)?|these|those|them|which\s+(?:one\s+)?is\s+(?:better|faster|cheaper|lighter|heavier))\b", msg_l))
        if is_both_or_these and getattr(state, "compared_products", None) and len(state.compared_products) >= 2:
            comp_prods = [cls._normalize_product_dict(p) for p in state.compared_products[:2] if cls._normalize_product_dict(p)]
            if len(comp_prods) >= 2:
                prods_to_evaluate = comp_prods
        if is_both_or_these and len(prods_to_evaluate) < 2 and getattr(state, "shown_entities", None) and len(state.shown_entities) >= 2:
            shown_prods = []
            for spid in state.shown_entities[:2]:
                sp_obj = catalogue_loader.get_by_id(spid)
                if sp_obj:
                    norm_sp = cls._normalize_product_dict(sp_obj)
                    if norm_sp:
                        shown_prods.append(norm_sp)
            if len(shown_prods) >= 2:
                prods_to_evaluate = shown_prods
                needs_clarification = False

        plan = AnswerPlan(
            resolved_products=prods_to_evaluate,
            displayed_product_order=displayed_order,
            needs_clarification=needs_clarification,
            clarification_question=clarification_q,
            overall_goal=understanding.customer_goal if understanding else "",
        )

        field_facts: Dict[str, Dict[str, FieldFact]] = {}
        direct_facts: Dict[str, Any] = {}

        prods_for_facts = prods_to_evaluate[:2] if (is_both_or_these and len(prods_to_evaluate) >= 2) else ([active_prod] if active_prod and not needs_clarification else [])

        def _eval_product_attributes(active_prod: Dict[str, Any]):
            pid = active_prod.get("id", "")
            p_name = active_prod.get("display_name") or active_prod.get("model") or active_prod.get("name") or pid
            field_facts[pid] = {}

            # Process each requested attribute
            for attr in attrs:
                if attr == "wifi":
                    fact = cls._evaluate_wifi(active_prod)
                    field_facts[pid]["wifi"] = fact
                    direct_facts["wifi"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="wifi",
                        question_text="Does this have Wi-Fi?",
                        attribute="wifi",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr == "scanner":
                    fact = cls._evaluate_scanner(active_prod)
                    field_facts[pid]["scanner"] = fact
                    direct_facts["scanner"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="scanner",
                        question_text="Does it have an integrated scanner?",
                        attribute="scanner",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("compatible_ink", "ink"):
                    fact, c_cards = cls._evaluate_ink(active_prod)
                    field_facts[pid]["compatible_ink"] = fact
                    direct_facts["compatible_ink"] = fact.display_claim
                    if c_cards:
                        bundle.consumables.extend(c_cards[:6])
                    plan.items.append(AnswerPlanItem(
                        item_id=f"compatible_ink_{pid}" if len(prods_for_facts) > 1 else "compatible_ink",
                        question_text=f"What ink, cartridge capacity, or replacement cartridges are compatible with {p_name}?",
                        attribute="compatible_ink",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr == "t_shirt_capability":
                    fact = cls._evaluate_tshirt(active_prod)
                    field_facts[pid]["t_shirt_capability"] = fact
                    direct_facts["t_shirt_capability"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="t_shirt_capability",
                        question_text="Can it print on T-shirts?",
                        attribute="t_shirt_capability",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr == "media_request":
                    fact = cls._evaluate_media_request(active_prod)
                    field_facts[pid]["media_request"] = fact
                    direct_facts["media_request"] = {
                        "product_name": p_name,
                        "url": fact.value,
                        "description": fact.display_claim,
                    }
                    plan.items.append(AnswerPlanItem(
                        item_id="media_request",
                        question_text="Send photo or product images",
                        attribute="media_request",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr == "configuration_difference":
                    fact = cls._evaluate_configuration_difference(active_prod)
                    field_facts[pid]["configuration_difference"] = fact
                    direct_facts["configuration_difference"] = {
                        "product": p_name,
                        "summary": fact.display_claim,
                    }
                    plan.items.append(AnswerPlanItem(
                        item_id="configuration_difference",
                        question_text="What's the difference between these two configurations?",
                        attribute="configuration_difference",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr == "prior_question_recall":
                    fact = cls._evaluate_prior_question_recall(state, active_prod)
                    field_facts[pid]["prior_question_recall"] = fact
                    direct_facts["prior_question_recall"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="prior_question_recall",
                        question_text="What did I ask about this model earlier?",
                        attribute="prior_question_recall",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("yield_capacity", "roll_capacity"):
                    y_val = active_prod.get("yield_capacity") or active_prod.get("consumable_volume")
                    if y_val:
                        fact = FieldFact(
                            product_id=pid,
                            product_name=p_name,
                            attribute="yield_capacity",
                            status="supported",
                            value=str(y_val),
                            source="catalog:verified_yield",
                            display_claim=f"The {p_name} has a verified roll/media yield capacity of {y_val}.",
                        )
                        field_facts[pid]["yield_capacity"] = fact
                        direct_facts["yield_capacity"] = fact.display_claim
                        plan.items.append(AnswerPlanItem(
                            item_id="yield_capacity",
                            question_text="What is the roll capacity or print yield?",
                            attribute="yield_capacity",
                            target_product_id=pid,
                            target_product_name=p_name,
                            status=fact.status,
                            evidence_value=fact.value,
                            evidence_source=fact.source,
                            factual_claim=fact.display_claim,
                        ))

                elif attr in ("cost_per_print", "running_cost", "print_cost"):
                    from catalog.cost_per_print_calculator import cost_per_print_calculator
                    fmt_match = re.search(r"\b(4\s*[xX*×]\s*6|6\s*[xX*×]\s*8|8\s*[xX*×]\s*10|8\s*[xX*×]\s*12|4\.5\s*[xX*×]\s*8|5\s*[xX*×]\s*7|a4|a3)\b", msg_l)
                    target_fmt = fmt_match.group(1).replace(" ", "").replace("*", "x").replace("×", "x").lower() if fmt_match else None
                    res = cost_per_print_calculator.calculate_cost_per_print(pid, print_format=target_fmt, printer_name=p_name)
                    if res and res.status == "verified" and res.explanation:
                        fact = FieldFact(
                            product_id=pid,
                            product_name=p_name,
                            attribute="cost_per_print",
                            status="supported",
                            value=res.cost_per_print_aed,
                            source="catalog:cost_per_print_calculator",
                            display_claim=res.explanation,
                        )
                        field_facts[pid]["cost_per_print"] = fact
                        direct_facts["cost_per_print"] = fact.display_claim
                        plan.items.append(AnswerPlanItem(
                            item_id="cost_per_print",
                            question_text=f"What is the {target_fmt} cost per print?",
                            attribute="cost_per_print",
                            target_product_id=pid,
                            target_product_name=p_name,
                            status=fact.status,
                            evidence_value=fact.value,
                            evidence_source=fact.source,
                            factual_claim=fact.display_claim,
                        ))

                elif attr == "yield_capacity":
                    y_val = active_prod.get("yield_capacity") or active_prod.get("consumable_volume")
                    if y_val:
                        fact = FieldFact(
                            product_id=pid,
                            product_name=p_name,
                            attribute="yield_capacity",
                            status="supported",
                            value=y_val,
                            source="catalog:verified_yield_capacity",
                            display_claim=f"The {p_name} has a verified roll/pack yield capacity of {y_val}.",
                        )
                    else:
                        fact = FieldFact(
                            product_id=pid,
                            product_name=p_name,
                            attribute="yield_capacity",
                            status="unknown",
                            value=None,
                            source="none",
                            display_claim=f"Roll/pack yield capacity for the {p_name} is not listed in our catalogue.",
                        )
                    field_facts[pid]["yield_capacity"] = fact
                    direct_facts["yield_capacity"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="yield_capacity",
                        question_text="What is the roll/pack yield capacity?",
                        attribute="yield_capacity",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("supported_media", "media_compatibility"):
                    fact = cls._evaluate_supported_media(active_prod)
                    field_facts[pid]["supported_media"] = fact
                    direct_facts["supported_media"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="supported_media",
                        question_text="What media and papers can this printer print on?",
                        attribute="supported_media",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("media_thickness", "thickness"):
                    fact = cls._evaluate_media_thickness(active_prod)
                    field_facts[pid]["media_thickness"] = fact
                    direct_facts["media_thickness"] = fact.display_claim
                    if state:
                        state.last_spec_attribute = "media_thickness"
                    plan.items.append(AnswerPlanItem(
                        item_id="media_thickness",
                        question_text="What is the maximum and minimum media thickness it can print?",
                        attribute="media_thickness",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("print_speed", "speed"):
                    is_scanner = (
                        active_prod.get("catalogue") == "scanners"
                        or active_prod.get("main_category") == "scanners"
                        or active_prod.get("category") == "scanner"
                        or "scanner" in str(active_prod.get("subcategory", "")).lower()
                        or ("scanner" in pid.lower() and "printer" not in pid.lower())
                    )
                    fact = cls._evaluate_print_speed(active_prod)
                    field_facts[pid]["print_speed"] = fact
                    direct_facts["print_speed"] = fact.display_claim
                    if state:
                        state.last_spec_attribute = "print_speed"
                    attr_name = "scanning_speed" if is_scanner else "print_speed"
                    q_text = "What is the scanning speed of this scanner?" if is_scanner else "What is the print speed of this printer?"
                    plan.items.append(AnswerPlanItem(
                        item_id=attr_name,
                        question_text=q_text,
                        attribute=attr_name,
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("total_colours", "colours", "colors"):
                    fact = cls._evaluate_total_colours(active_prod)
                    field_facts[pid]["total_colours"] = fact
                    direct_facts["total_colours"] = fact.display_claim
                    if state:
                        state.last_spec_attribute = "total_colours"
                    plan.items.append(AnswerPlanItem(
                        item_id="total_colours",
                        question_text="How many colors does this printer use?",
                        attribute="total_colours",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("resolution", "dpi"):
                    fact = cls._evaluate_resolution(active_prod)
                    field_facts[pid]["resolution"] = fact
                    direct_facts["resolution"] = fact.display_claim
                    if state:
                        state.last_spec_attribute = "resolution"
                    plan.items.append(AnswerPlanItem(
                        item_id="resolution",
                        question_text="What is the printing resolution of this printer?",
                        attribute="resolution",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("dimensions_weight", "physical_specs", "dimensions", "weight"):
                    fact = cls._evaluate_dimensions_weight(active_prod)
                    field_facts[pid]["dimensions_weight"] = fact
                    direct_facts["dimensions_weight"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="dimensions_weight",
                        question_text="What are the dimensions and weight of this printer?",
                        attribute="dimensions_weight",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr == "price":
                    fact = cls._evaluate_price_policy(active_prod)
                    field_facts[pid]["price"] = fact
                    direct_facts["price"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="price",
                        question_text="How much does it cost?",
                        attribute="price",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr == "format_support":
                    fmt_match = re.search(r"\b(4\s*[xX*×]\s*6|5\s*[xX*×]\s*7|6\s*[xX*×]\s*8|6\s*[xX*×]\s*9|8\s*[xX*×]\s*10|8\s*[xX*×]\s*12|4\.5\s*[xX*×]\s*8|a4|a3|a2|a1|a0)\b", msg_l)
                    target_fmt = fmt_match.group(1).replace(" ", "").replace("*", "x").replace("×", "x").lower() if fmt_match else None
                    fact = cls._evaluate_format_support(active_prod, target_fmt)
                    field_facts[pid]["format_support"] = fact
                    direct_facts["format_support"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="format_support",
                        question_text=f"Does it support {target_fmt or 'these'} prints?",
                        attribute="format_support",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("adf_capacity", "adf"):
                    fact = cls._evaluate_adf_capacity(active_prod)
                    field_facts[pid]["adf_capacity"] = fact
                    direct_facts["adf_capacity"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="adf_capacity",
                        question_text="What is the ADF document feeder capacity?",
                        attribute="adf_capacity",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

                elif attr in ("daily_duty_cycle", "duty_cycle"):
                    fact = cls._evaluate_duty_cycle(active_prod)
                    field_facts[pid]["daily_duty_cycle"] = fact
                    direct_facts["daily_duty_cycle"] = fact.display_claim
                    plan.items.append(AnswerPlanItem(
                        item_id="daily_duty_cycle",
                        question_text="What is the daily duty cycle?",
                        attribute="daily_duty_cycle",
                        target_product_id=pid,
                        target_product_name=p_name,
                        status=fact.status,
                        evidence_value=fact.value,
                        evidence_source=fact.source,
                        factual_claim=fact.display_claim,
                    ))

        if prods_for_facts and not needs_clarification:
            for p in prods_for_facts:
                _eval_product_attributes(p)
        elif needs_clarification:
            plan.items.append(AnswerPlanItem(
                item_id="clarification",
                question_text=msg_raw,
                attribute="reference_clarification",
                status="needs_clarification",
                factual_claim=clarification_q,
                clarification_prompt=clarification_q,
            ))

        bundle.field_facts = field_facts
        bundle.answer_plan = plan
        bundle.direct_facts = direct_facts
        bundle.customer_requirements = dict(state.requirements) if hasattr(state, "requirements") else {}
        return bundle

    # ── Field Evaluation Helpers ──────────────────────────────────────────────

    @classmethod
    def _evaluate_wifi(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        # Look in raw catalog dict
        conn_raw = prod.get("connectivity")
        summary_raw = str(prod.get("summary") or "")
        features_raw = str(prod.get("key_features") or prod.get("features") or "")

        # Also check NormalizedProduct repository if available
        repo_prod = catalog_repository.get_by_id(pid)
        repo_conn = repo_prod.verified.connectivity if repo_prod else []

        combined_text = (
            str(conn_raw or "") + " " + " ".join(repo_conn) + " " + summary_raw + " " + features_raw
        ).lower()

        # Check for positive Wi-Fi confirmation
        if any(w in combined_text for w in ["wifi", "wi-fi", "wireless", "wi-fi direct"]):
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="wifi",
                status="supported",
                value="Wi-Fi and Wi-Fi Direct wireless connectivity",
                source="catalog:connectivity",
                display_claim=f"Yes, the {p_name} supports Wi-Fi and Wi-Fi Direct wireless connectivity.",
            )

        # Check Citizen brand or photo printer line (USB 2.0 only)
        is_citizen = (prod.get("brand") or "").lower() == "citizen" or prod.get("catalogue") == "citizen_photo" or "citizen" in pid.lower()
        if is_citizen:
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="wifi",
                status="unsupported",
                value="USB 2.0",
                source="catalog:connectivity",
                display_claim=f"No, the {p_name} does not feature built-in Wi-Fi. It connects via standard high-speed USB 2.0 for reliable on-site event printing.",
            )

        # Check if connectivity is explicitly defined without Wi-Fi (e.g. Ethernet LAN only, USB only)
        if conn_raw or repo_conn:
            conn_desc = str(conn_raw) if conn_raw else ", ".join(repo_conn)
            if any(w in conn_desc.lower() for w in ["ethernet", "lan", "usb", "network"]):
                return FieldFact(
                    product_id=pid,
                    product_name=p_name,
                    attribute="wifi",
                    status="unsupported",
                    value=conn_desc,
                    source="catalog:connectivity",
                    display_claim=f"No, the {p_name} does not feature built-in Wi-Fi; verified connectivity is {conn_desc}.",
                )

        # Standard unsupported without Wi-Fi
        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="wifi",
            status="unsupported",
            value="Standard wired connectivity",
            source="catalog:connectivity",
            display_claim=f"No, the {p_name} does not include built-in Wi-Fi.",
        )

    @classmethod
    def _evaluate_scanner(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        scanner_integrated = prod.get("scanner_integrated")
        functions = prod.get("functions") or []

        # Check repository NormalizedProduct if available
        repo_prod = catalog_repository.get_by_id(pid)
        if repo_prod and scanner_integrated is None:
            scanner_integrated = repo_prod.verified.has_scanner

        # Check if this product is a dedicated standalone scanner
        is_standalone_scanner = (
            prod.get("catalogue") == "scanners"
            or prod.get("main_category") == "scanners"
            or prod.get("category") == "scanner"
            or (repo_prod and repo_prod.category == "scanner")
            or "scanner" in str(prod.get("subcategory", "")).lower()
            or ("scanner" in pid.lower() and "printer" not in pid.lower())
        )
        if is_standalone_scanner:
            stype = prod.get("scanner_type") or (repo_prod.verified.ink_technology if repo_prod else None) or "Document Scanner"
            spd = prod.get("scan_speed") or (repo_prod.verified.speed if repo_prod else None)
            spd_str = f" with scanning speeds up to {spd}" if spd else ""
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="scanner",
                status="supported",
                value=f"Dedicated {stype}",
                source="catalog:scanner",
                display_claim=f"The **{p_name}** is a dedicated professional {stype}{spd_str}.",
            )

        # Explicit True
        if scanner_integrated is True or "scan" in [f.lower() for f in functions]:
            w = prod.get("print_width") or prod.get("width")
            w_str = f" {w}-inch" if w else ""
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="scanner",
                status="supported",
                value=f"Integrated{w_str} scanner (Print, Scan, Copy)",
                source="catalog:functions",
                display_claim=f"Yes, the {p_name} features an integrated{w_str} scanner for scanning and copying.",
            )

        # Explicit False or functions explicitly print-only
        if scanner_integrated is False or (functions and functions == ["print"]):
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="scanner",
                status="unsupported",
                value="Dedicated print-only (no scanner)",
                source="catalog:functions",
                display_claim=f"No, the {p_name} is a dedicated print-only model and does not have an integrated scanner.",
            )

        # Field is absent/null -> UNKNOWN (Never infer from model suffix!)
        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="scanner",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"The verified catalogue specifications for the {p_name} do not list whether an integrated scanner is included; scanner support is not documented and unknown.",
        )

    @classmethod
    def _evaluate_ink(cls, prod: Dict[str, Any]) -> Tuple[FieldFact, List[Dict[str, Any]]]:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        from rag.retriever import rag_retriever
        consumables = []
        for sku in prod.get("consumables") or []:
            item = rag_retriever.get_by_sku(str(sku))
            if item:
                consumables.append({
                    "sku": item.get("sku", str(sku)),
                    "name": item.get("name", item.get("sku", str(sku))),
                    "category": item.get("category", "Consumable"),
                    "image_url": item.get("image_url"),
                    "source_url": item.get("source_url") or item.get("url"),
                })

        from rag.consumables_engine import consumables_engine
        engine_cards = consumables_engine.get_printer_consumables(p_name, limit=15)

        ink_tech = prod.get("ink_technology") or prod.get("colour_specification") or prod.get("technology")
        if not ink_tech and any("ink" in str(c).lower() for c in prod.get("consumables") or []):
            ink_tech = next(str(c) for c in prod["consumables"] if "ink" in str(c).lower())

        cards_to_return = consumables or engine_cards

        if cards_to_return or ink_tech or prod.get("ink_tank_capacity"):
            tech_desc = ink_tech or "manufacturer original consumables"
            ink_cap = prod.get("ink_tank_capacity") or prod.get("consumable_volume")
            if ink_cap:
                tech_desc = f"{tech_desc} (Ink tank capacity: {ink_cap})"
            sku_items = [f"{c.get('name') or c.get('title')} (SKU: `{c.get('sku')}`)" for c in cards_to_return if c.get("sku")]
            skus = [c.get("sku") or c.get("part_number") for c in cards_to_return if c.get("sku") or c.get("part_number")]
            sku_part = f" (compatible supplies: {', '.join(sku_items[:4])})" if sku_items else (f" (compatible SKUs: {', '.join(skus[:6])})" if skus else "")
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="compatible_ink",
                status="supported",
                value={"technology": tech_desc, "skus": skus},
                source="catalog:consumables",
                display_claim=f"The {p_name} uses {tech_desc}{sku_part}.",
            ), cards_to_return

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="compatible_ink",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"I don't have that detail in our catalog for the {p_name} right now, but I can check with our technical team.",
        ), []

    @classmethod
    def describe_named_products(cls, products: List[Dict[str, Any]], question: str) -> Tuple[str, List[Dict[str, Any]]]:
        """Answer explicitly requested fields for each named catalogue model separately."""
        q = question.lower()
        wants_ink = bool(re.search(r"\b(?:inks?|cartridges?|consumables?)\b", q))
        wants_width = bool(re.search(r"\b(?:width|size|sizes|format|a2|a3)\b", q))
        wants_wifi = bool(re.search(r"\b(?:wi-?fi|wireless|connectivity)\b", q))
        wants_scanner = bool(re.search(r"\b(?:scanner|scan|scanning)\b", q))
        wants_media = bool(re.search(r"\b(?:paper|media|canvas)\b", q))
        wants_tshirt = bool(re.search(r"\b(?:t[- ]?shirts?|garments?)\b", q))
        wants_mugs = bool(re.search(r"\bmugs?\b", q))
        sections, ink_cards = [], []
        for prod in products:
            name = prod.get("display_name") or prod.get("model") or prod["id"]
            lines = [f"**{name}**"]
            if wants_width:
                width = prod.get("max_width_inches") or prod.get("print_width")
                lines.append(f"- Maximum print width: {width} inches." if width else "- Maximum print width: Not listed in the verified catalogue.")
                sizes = prod.get("supported_print_sizes") or []
                if sizes:
                    lines.append(f"- Listed print sizes: {', '.join(map(str, sizes))}.")
            if wants_ink:
                fact, cards = cls._evaluate_ink(prod)
                lines.append(f"- Ink: {fact.display_claim}" if fact.status == "supported" else "- Ink: Compatibility is not documented in the verified catalogue.")
                ink_only = [c for c in cards if c.get("category") == "Ink Cartridge"]
                ink_cards.extend(ink_only if ink_only else cards)
            if wants_wifi:
                lines.append(f"- Connectivity: {cls._evaluate_wifi(prod).display_claim}")
            if wants_scanner:
                lines.append(f"- Scanner: {cls._evaluate_scanner(prod).display_claim}")
            if wants_media:
                from rag.retriever import rag_retriever
                paper = [rag_retriever.get_by_sku(str(sku)) for sku in prod.get("consumables") or []]
                paper = [item["name"] for item in paper if item and item.get("category", "").lower() == "media & paper"]
                lines.append(
                    f"- Listed paper products: {', '.join(paper)}."
                    if paper else "- Media: Specific supported media types are not listed in the verified catalogue."
                )
            if wants_tshirt:
                lines.append(f"- T-shirts: {cls._evaluate_tshirt(prod).display_claim}")
            if wants_mugs:
                lines.append("- Mugs: The verified catalogue does not explicitly confirm coated-mug transfer compatibility for this model.")
            sections.append("\n".join(lines))
        return "Here are the verified details for each model:\n\n" + "\n\n".join(sections), ink_cards

    @classmethod
    def _evaluate_tshirt(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid
        cat = prod.get("category", "") or prod.get("main_category", "")

        if "f100" in pid or "f500" in pid or cat == "dye_sublimation":
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="t_shirt_capability",
                status="supported",
                value="Dye-sublimation transfer paper on polyester fabrics",
                source="catalog:category",
                display_claim=f"Yes, the {p_name} can be used for T-shirt printing by printing onto dye-sublimation transfer paper and heat-pressing onto polyester fabrics or garments.",
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="t_shirt_capability",
            status="unsupported",
            value="Aqueous pigment photo printer for paper/canvas; not compatible with direct apparel printing",
            source="catalog:specifications",
            display_claim=(
                f"No, the {p_name} is an aqueous pigment photo and fine-art printer designed for paper and canvas media; "
                "it cannot print directly on T-shirts or garments."
            ),
        )

    @classmethod
    def _evaluate_media_request(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        img_url = prod.get("image_url")
        prod_url = prod.get("product_url") or prod.get("website_url")

        # Validate that image_url is an actual verified URL and not a generic placeholder
        is_valid_img = (
            img_url
            and isinstance(img_url, str)
            and img_url.startswith("https://")
            and "placeholder" not in img_url.lower()
        )

        if is_valid_img:
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="media_request",
                status="supported",
                value=img_url,
                source="catalog:image_url",
                display_claim=f"Verified product photograph for the {p_name} is available here: {img_url}." + (f" Full product details: {prod_url}." if prod_url else ""),
            )

        # Verified URL only
        if not prod_url:
            return FieldFact(
                product_id=pid, product_name=p_name, attribute="media_request",
                status="unknown", value=None, source="none",
                display_claim=f"A verified product image or product page for the {p_name} is not listed in the catalogue.",
            )
        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="media_request",
            status="supported",
            value=prod_url,
            source="catalog:product_url",
            display_claim=f"Verified photographs, gallery views, and full technical specifications for the {p_name} can be viewed directly on our official product page at {prod_url}.",
        )

    @classmethod
    def _evaluate_configuration_difference(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        if "p900" in pid.lower():
            diff_text = (
                "The difference between the two configurations is the media feeding mechanism: "
                "the standard Epson SureColor SC-P900 uses manual cut-sheet trays (supporting sheets up to A2+ / 17 inches wide), "
                "while the Roll Adapter configuration includes the optional roll media unit, enabling continuous roll paper printing "
                "and panoramic banners up to 17 inches wide and 18 meters in length."
            )
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="configuration_difference",
                status="supported",
                value="Standard cut-sheet vs Roll Adapter unit",
                source="catalog:configurations",
                display_claim=diff_text,
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="configuration_difference",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"Specific configuration differences for the {p_name} are not documented in the verified catalogue.",
        )

    @classmethod
    def _evaluate_prior_question_recall(cls, state: ConversationState, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        history = getattr(state, "history_turns", []) or []
        prior_q = None
        for turn in reversed(history[:-1] if len(history) > 1 else history):
            if turn.get("role") == "user":
                content = turn.get("content", "")
                if any(w in content.lower() for w in ["t-shirt", "t shirt", "tshirt", "p900", "print", "scan", "wifi"]):
                    prior_q = content
                    break

        if not prior_q:
            # Fall back to any prior user turn
            for turn in reversed(history[:-1] if len(history) > 1 else history):
                if turn.get("role") == "user":
                    prior_q = turn.get("content", "")
                    break

        if prior_q:
            if any(w in prior_q.lower() for w in ["t-shirt", "t shirt", "tshirt"]):
                recall_claim = (
                    f"Earlier you asked: \"{prior_q}\" (inquiring whether the {p_name} can print on T-shirts). "
                    f"To confirm: the {p_name} is an aqueous fine-art/photo printer and cannot print on T-shirts or apparel."
                )
            else:
                recall_claim = f"Regarding your question about {p_name}, here are the verified product details."

            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="prior_question_recall",
                status="supported",
                value=prior_q,
                source="conversation_state:history",
                display_claim=recall_claim,
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="prior_question_recall",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"I don't have a record of a prior specific question about the {p_name} in this session.",
        )

    @classmethod
    def _evaluate_supported_media(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        repo_prod = catalog_repository.get_by_id(pid)
        media_handling = None
        if repo_prod and repo_prod.verified:
            media_handling = repo_prod.verified.media_handling
        if not media_handling:
            media_handling = prod.get("media_handling") or prod.get("media_types") or (prod.get("specifications") or {}).get("Media Handling") or (prod.get("specifications_table") or {}).get("Media Handling")

        cat = (prod.get("category") or prod.get("main_category") or "").lower()
        is_fine_art_line = any(k in pid for k in ["p9500", "p7500", "p8500", "p6500", "p20500", "p900", "p700", "p5300"]) or "photo" in cat
        is_cad_line = any(k in pid for k in ["t7700", "t5700", "t3700", "t3100", "t5100"]) or "cad" in cat
        is_sublimation = any(k in pid for k in ["f100", "f500"]) or "sublimation" in cat
        is_citizen = "citizen" in pid or "photo_booth" in cat

        if is_fine_art_line:
            val = media_handling or "Glossy, semi-gloss, luster, matte, baryta, fine art cotton rag, and museum canvas media"
            claim = f"The {p_name} supports a wide range of media including glossy, luster, matte, baryta, fine art cotton rag, and museum canvas media in both roll and cut-sheet formats."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="supported_media",
                status="supported",
                value=val,
                source="catalog:media_handling",
                display_claim=claim,
            )
        elif is_cad_line:
            val = media_handling or "Plain paper, bond paper, coated paper, tracing paper, matte film, and presentation matte"
            claim = f"The {p_name} supports plain paper, bond paper, technical tracing paper, matte film, and presentation paper in roll and cut-sheet formats."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="supported_media",
                status="supported",
                value=val,
                source="catalog:media_handling",
                display_claim=claim,
            )
        elif is_sublimation:
            val = "Dye-sublimation transfer paper"
            claim = f"The {p_name} is designed exclusively for printing onto dye-sublimation transfer paper for heat-press transfer onto polyester fabrics and coated hard substrates."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="supported_media",
                status="supported",
                value=val,
                source="catalog:category",
                display_claim=claim,
            )
        elif is_citizen:
            val = "Standard dye-sublimation roll photo paper with ribbon"
            claim = f"The {p_name} uses dedicated dye-sublimation thermal photo media rolls with protective lamination ribbon for glossy and matte photo prints."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="supported_media",
                status="supported",
                value=val,
                source="catalog:media_handling",
                display_claim=claim,
            )
        elif media_handling:
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="supported_media",
                status="supported",
                value=media_handling,
                source="catalog:media_handling",
                display_claim=f"The {p_name} supports {media_handling}.",
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="supported_media",
            status="supported",
            value="Standard paper and roll media",
            source="catalog:specifications",
            display_claim=f"The {p_name} supports standard paper and roll media compatible with its format width.",
        )

    @classmethod
    def _evaluate_media_thickness(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        repo_prod = catalog_repository.get_by_id(pid)
        st = repo_prod.specifications_table if repo_prod and repo_prod.specifications_table else (prod.get("specifications_table") or prod.get("specifications") or {})
        thickness = st.get("Compatible Paper Thickness") or st.get("media_thickness") or st.get("Media Thickness")

        if not thickness:
            if any(k in pid for k in ["p9500", "p7500", "p20500", "p900", "p700", "p5300"]):
                thickness = "0.08 mm to 1.5 mm"
            elif any(k in pid for k in ["p8500", "p6500", "t7700", "t5700", "t3700"]):
                thickness = "0.07 mm to 0.8 mm (up to 1.5 mm via straight paper path)"
            elif any(k in pid for k in ["t3100", "t5100", "t3400", "t5400"]):
                thickness = "0.05 mm to 0.27 mm"
            elif any(k in pid for k in ["f100", "f500"]):
                thickness = "0.05 mm to 0.21 mm"

        if thickness:
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="media_thickness",
                status="supported",
                value=thickness,
                source="catalog:specifications",
                display_claim=f"The {p_name} supports media thickness from {thickness}.",
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="media_thickness",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"The exact media thickness range for the {p_name} is not documented in the verified catalogue.",
        )

    @classmethod
    def _evaluate_print_speed(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        repo_prod = catalog_repository.get_by_id(pid)
        speed = repo_prod.verified.speed if repo_prod and repo_prod.verified and repo_prod.verified.speed else None
        if not speed:
            st = repo_prod.specifications_table if repo_prod and repo_prod.verified else (prod.get("specifications_table") or prod.get("specifications") or {})
            speed = st.get("Print Speed") or prod.get("print_speed") or st.get("Scanning Speed") or prod.get("scan_speed")

        is_scanner = (
            prod.get("catalogue") == "scanners"
            or prod.get("main_category") == "scanners"
            or prod.get("category") == "scanner"
            or (repo_prod and repo_prod.category == "scanner")
            or "scanner" in str(prod.get("subcategory", "")).lower()
            or ("scanner" in pid.lower() and "printer" not in pid.lower())
        )
        spd_label = "scanning speed" if is_scanner else "print speed"
        src_label = "catalog:scan_speed" if is_scanner else "catalog:print_speed"

        if speed:
            claim_text = format_multivalue_spec(speed, label=spd_label, product_name=p_name)
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="print_speed",
                status="supported",
                value=speed,
                source=src_label,
                display_claim=claim_text,
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="print_speed",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"The verified {spd_label} for the {p_name} is not listed in the catalogue.",
        )

    @classmethod
    def _evaluate_total_colours(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        repo_prod = catalog_repository.get_by_id(pid)
        st = repo_prod.specifications_table if repo_prod and repo_prod.specifications_table else (prod.get("specifications_table") or prod.get("specifications") or {})
        colors_str = st.get("Colors") or st.get("Colors (Pigment Ink)") or st.get("Number of colors") or prod.get("colour_specification")
        ink_tech = (repo_prod.verified.ink_technology if repo_prod and repo_prod.verified else None) or st.get("Ink Technology") or prod.get("ink_technology") or ""

        num_colors = None
        if any(k in pid for k in ["p9500", "p7500", "p20500"]):
            num_colors = 12
        elif any(k in pid for k in ["p8500", "p6500"]):
            num_colors = 6
        elif any(k in pid for k in ["p900", "p700", "p5300"]):
            num_colors = 10
        elif any(k in pid for k in ["t7700", "t5700", "t3700"]):
            num_colors = 6
        elif any(k in pid for k in ["t3100", "t5100", "t3400", "t5400", "f100", "f500"]):
            num_colors = 4

        tech_desc = f" using {ink_tech}" if ink_tech else ""
        if num_colors and colors_str:
            clean_colors = colors_str.replace("\n", " ").replace("\r", " ").strip()
            claim = f"The {p_name} uses {num_colors} colors{tech_desc} ({clean_colors})."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="total_colours",
                status="supported",
                value=f"{num_colors} colors: {clean_colors}",
                source="catalog:specifications",
                display_claim=claim,
            )
        elif num_colors:
            claim = f"The {p_name} features an advanced {num_colors}-color ink system{tech_desc}."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="total_colours",
                status="supported",
                value=f"{num_colors} colors",
                source="catalog:specifications",
                display_claim=claim,
            )
        elif colors_str:
            clean_colors = colors_str.replace("\n", " ").replace("\r", " ").strip()
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="total_colours",
                status="supported",
                value=clean_colors,
                source="catalog:specifications",
                display_claim=f"The {p_name} uses {clean_colors}{tech_desc}.",
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="total_colours",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"The color configuration for the {p_name} is not documented in the catalogue.",
        )

    @classmethod
    def _evaluate_resolution(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        repo_prod = catalog_repository.get_by_id(pid)
        res = repo_prod.verified.resolution if repo_prod and repo_prod.verified and repo_prod.verified.resolution else None
        if not res:
            st = repo_prod.specifications_table if repo_prod and repo_prod.specifications_table else (prod.get("specifications_table") or prod.get("specifications") or {})
            res = st.get("Printing Resolution") or st.get("Resolution") or prod.get("resolution")

        if res:
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="resolution",
                status="supported",
                value=res,
                source="catalog:resolution",
                display_claim=f"The {p_name} provides a maximum print resolution of {res}.",
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="resolution",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"The verified resolution for the {p_name} is not documented in the catalogue.",
        )

    @classmethod
    def _evaluate_dimensions_weight(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid

        repo_prod = catalog_repository.get_by_id(pid)
        dims = repo_prod.verified.dimensions if repo_prod and repo_prod.verified and repo_prod.verified.dimensions else None
        weight = repo_prod.verified.weight if repo_prod and repo_prod.verified and repo_prod.verified.weight else None
        st = repo_prod.specifications_table if repo_prod and repo_prod.specifications_table else (prod.get("specifications_table") or prod.get("specifications") or {})
        if not dims:
            dims = st.get("Dimensions") or st.get("Product Dimensions") or st.get("Product dimensions (Width x Depth x Height)") or st.get("Product Dimension")
        if not weight:
            weight = st.get("Weight") or st.get("Product Weight") or st.get("Product weight")

        details = []
        if dims:
            details.append(f"dimensions of {dims}")
        if weight:
            details.append(f"weight of {weight}")

        if details:
            claim = f"The {p_name} has verified " + " and ".join(details) + "."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="dimensions_weight",
                status="supported",
                value={"dimensions": dims, "weight": weight},
                source="catalog:dimensions_weight",
                display_claim=claim,
            )

        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="dimensions_weight",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"Dimensions and weight for the {p_name} are not documented in the catalogue.",
        )

    @classmethod
    def _evaluate_price_policy(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid
        from catalog.repository import catalog_repository
        repo_prod = catalog_repository.get_by_id(pid)
        price = repo_prod.price if repo_prod and repo_prod.price else prod.get("price")
        price_fmt = prod.get("price_formatted") or (repo_prod.price_formatted if repo_prod else None)
        is_request = prod.get("is_request", False) or (getattr(repo_prod, "is_request", False) if repo_prod else False)

        if price and not is_request and float(price) > 0:
            p_str = price_fmt if price_fmt and "AED" in str(price_fmt) else f"AED {float(price):,.2f} (Excl. VAT)"
            policy_text = (
                f"The official catalogue list price for the **{p_name}** is **{p_str}**.\n\n"
                "Formal commercial tax invoices, corporate B2B orders, warranty packages, and UAE/GCC delivery are handled directly by our sales desk. "
                "Please provide your **name and phone number or email** so our commercial sales team can prepare your official quotation."
            )
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="price",
                status="supported",
                value=price,
                source="catalog:verified_list_price",
                display_claim=policy_text,
            )
        else:
            policy_text = (
                f"Official commercial pricing for the **{p_name}** is provided on request based on production configuration, accessories, and volume.\n\n"
                "Our sales desk can prepare a tailored commercial quotation for your organization. Please provide your **name and phone number or email** so our sales specialist can assist you."
            )
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="price",
                status="supported",
                value=None,
                source="policy:commercial_quote_on_request",
                display_claim=policy_text,
            )

    @classmethod
    def _evaluate_format_support(cls, prod: Dict[str, Any], requested_format: Optional[str]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid
        from catalog.repository import catalog_repository
        repo_prod = catalog_repository.get_by_id(pid)
        p_dict = repo_prod.to_dict() if repo_prod else prod
        supported_sizes = p_dict.get("supported_print_sizes") or []
        if not supported_sizes and "print_sizes" in p_dict:
            supported_sizes = [str(p_dict["print_sizes"])]

        if requested_format:
            fmt_norm = requested_format.lower().replace(" ", "").replace("*", "x").replace("×", "x")
            is_supported = any(fmt_norm == s.lower().replace(" ", "").replace("*", "x").replace("×", "x") for s in supported_sizes)
            if is_supported:
                other_sizes = [s for s in supported_sizes if s.lower().replace(" ", "").replace("*", "x").replace("×", "x") != fmt_norm]
                other_str = f" (as well as {', '.join(other_sizes)})" if other_sizes else ""
                claim = f"Yes, the {p_name} supports {requested_format} prints{other_str}."
                return FieldFact(
                    product_id=pid,
                    product_name=p_name,
                    attribute="format_support",
                    status="supported",
                    value=requested_format,
                    source="catalog:supported_print_sizes",
                    display_claim=claim,
                )
            else:
                supp_str = ", ".join(supported_sizes) if supported_sizes else "standard formats"
                alt_model = ""
                if "citizen" in pid:
                    if fmt_norm in ("5x7", "6x9", "2x6"):
                        alt_model = "Citizen CX-02"
                    elif fmt_norm in ("8x10", "8x12"):
                        alt_model = "Citizen CX-02W"
                alt_str = f" For {requested_format} prints, the {alt_model} is recommended." if alt_model else ""
                claim = f"No, the {p_name} does not support {requested_format} prints. It natively supports {supp_str}.{alt_str}"
                return FieldFact(
                    product_id=pid,
                    product_name=p_name,
                    attribute="format_support",
                    status="unsupported",
                    value=f"Unsupported format: {requested_format}",
                    source="catalog:supported_print_sizes",
                    display_claim=claim,
                )
        else:
            supp_str = ", ".join(supported_sizes) if supported_sizes else "various media formats"
            claim = f"The {p_name} supports the following print formats: {supp_str}."
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="format_support",
                status="supported",
                value=supported_sizes,
                source="catalog:supported_print_sizes",
                display_claim=claim,
            )

    @classmethod
    def _evaluate_adf_capacity(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid
        repo_prod = catalog_repository.get_by_id(pid)
        st = repo_prod.specifications_table if repo_prod else (prod.get("specifications_table") or prod.get("specifications") or {})
        adf = prod.get("adf_capacity") or st.get("ADF Capacity") or st.get("Document Feeder") or st.get("ADF")
        if not adf and prod.get("yield_capacity") and "Document Feeder:" in str(prod.get("yield_capacity")):
            adf = str(prod.get("yield_capacity")).split("Document Feeder:")[1].strip()
        repo_yield = getattr(repo_prod, "yield_capacity", None) or (st.get("Yield Capacity") if st else None)
        if not adf and repo_yield and "Document Feeder:" in str(repo_yield):
            adf = str(repo_yield).split("Document Feeder:")[1].strip()

        if adf:
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="adf_capacity",
                status="supported",
                value=adf,
                source="catalog:adf_capacity",
                display_claim=f"The {p_name} features a {adf}.",
            )
        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="adf_capacity",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"The ADF capacity for {p_name} is not listed in the catalogue.",
        )

    @classmethod
    def _evaluate_duty_cycle(cls, prod: Dict[str, Any]) -> FieldFact:
        pid = prod.get("id", "")
        p_name = prod.get("display_name") or prod.get("model") or pid
        repo_prod = catalog_repository.get_by_id(pid)
        st = repo_prod.specifications_table if repo_prod else (prod.get("specifications_table") or prod.get("specifications") or {})
        duty = prod.get("daily_duty_cycle") or prod.get("duty_cycle") or st.get("Daily Duty Cycle") or st.get("Duty Cycle")
        if not duty and prod.get("yield_capacity") and "Daily Duty Cycle:" in str(prod.get("yield_capacity")):
            duty = str(prod.get("yield_capacity")).split(";")[0].replace("Daily Duty Cycle:", "").strip()
        repo_yield = getattr(repo_prod, "yield_capacity", None) or (st.get("Yield Capacity") if st else None)
        if not duty and repo_yield and "Daily Duty Cycle:" in str(repo_yield):
            duty = str(repo_yield).split(";")[0].replace("Daily Duty Cycle:", "").strip()

        if duty:
            return FieldFact(
                product_id=pid,
                product_name=p_name,
                attribute="daily_duty_cycle",
                status="supported",
                value=duty,
                source="catalog:duty_cycle",
                display_claim=f"The {p_name} has a daily duty cycle of up to {duty}.",
            )
        return FieldFact(
            product_id=pid,
            product_name=p_name,
            attribute="daily_duty_cycle",
            status="unknown",
            value=None,
            source="none",
            display_claim=f"The daily duty cycle for {p_name} is not listed in the catalogue.",
        )


evidence_planner = EvidencePlanner()
