#!/usr/bin/env python3
"""
Comprehensive Audit Script for Epson Dye-Sublimation Printers (SureColor F-Series).
Mirrors the structure and rigor of:
  - scripts/audit_citizen_and_epson_photo.py
  - scripts/audit_office_printers.py
  - scripts/audit_technical_printers.py

Audits SC-F100 (A4 desktop) and SC-F500 (24-inch roll) across:
  - Bottle refill ink system (T49N 140ml EcoTank)
  - Applications (promotional mugs, phone covers, apparel, sportswear, soft signage)
  - Media handling (A4 cut-sheet vs 24" roll + auto-switch sheet feed)
  - OEKO-TEX ECO PASSPORT safety certification
  - Sublimation transfer process (mirror printing onto transfer paper -> heat press onto polyester/coated items)
"""

import sys
import os
import json
import logging

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

logging.basicConfig(level=logging.ERROR)

from domain.conversation_state import ConversationState
from agent.orchestrator import orchestrator

TEST_CASES = [
    # --- SC-F100 Desktop Sublimation Tests ---
    {
        "category": "Dye-Sublimation Desktop (A4)",
        "model": "Epson SureColor SC-F100",
        "query": "Tell me about the Epson SureColor SC-F100 desktop sublimation printer.",
        "expected_keywords": ["a4", "sublimation"],
        "expected_cards": ["epson-sc-f100"],
        "disallowed": ["citizen", "workforce"],
    },
    {
        "category": "Dye-Sublimation Ink Refill System",
        "model": "Epson SureColor SC-F100",
        "query": "What ink system and refill bottles does the Epson SC-F100 use?",
        "expected_either_keywords": [["140ml", "bottle", "ultrachrome ds", "t49n"]],
        "disallowed": ["citizen"],
    },
    {
        "category": "Dye-Sublimation Giftware Application",
        "model": "Epson SureColor SC-F100",
        "query": "I want to print on mugs, phone cases, and personalized gifts. What printer do you recommend?",
        "expected_either_keywords": [["sc-f100", "f100", "sublimation"]],
        "expected_cards": ["epson-sc-f100"],
        "disallowed": ["am-c4000", "wf-c879r"],
    },
    {
        "category": "Dye-Sublimation Process & Fabric Substrates",
        "model": "Epson SureColor SC-F100",
        "query": "Can the Epson SC-F100 print directly onto 100% cotton t-shirts?",
        "expected_either_keywords": [["polyester", "transfer", "heat press", "cotton"]],
        "disallowed": ["citizen"],
    },

    # --- SC-F500 24-inch Wide Format Sublimation Tests ---
    {
        "category": "Dye-Sublimation Wide Format (24-inch)",
        "model": "Epson SureColor SC-F500",
        "query": "What is the maximum print width and roll size of the Epson SC-F500?",
        "expected_keywords": ["24"],
        "expected_cards": ["epson-sc-f500"],
        "disallowed": ["citizen", "workforce"],
    },
    {
        "category": "Dye-Sublimation Apparel & Sportswear",
        "model": "Epson SureColor SC-F500",
        "query": "Can the Epson SC-F500 print apparel, sportswear, and soft signage?",
        "expected_either_keywords": [["apparel", "sportswear", "signage", "textile", "polyester", "garment"]],
        "expected_cards": ["epson-sc-f500"],
        "disallowed": ["citizen"],
    },
    {
        "category": "Dye-Sublimation Media Feeding & Roll Handling",
        "model": "Epson SureColor SC-F500",
        "query": "How does media loading and paper feed work on the Epson SC-F500?",
        "expected_either_keywords": [["roll", "sheet", "auto", "feed", "transfer", "paper", "media"]],
        "disallowed": ["citizen"],
    },
    {
        "category": "Dye-Sublimation Continuous Ink Refill",
        "model": "Epson SureColor SC-F500",
        "query": "Can you refill ink in the Epson SC-F500 while it is printing?",
        "expected_either_keywords": [["bottle", "refill", "140", "ink"]],
        "disallowed": ["citizen"],
    },

    # --- Cross-Model Sublimation Comparison & Ecosystem ---
    {
        "category": "Dye-Sublimation Portfolio Comparison",
        "model": "SC-F100 vs SC-F500",
        "query": "What is the difference between the SC-F100 and SC-F500 sublimation printers?",
        "expected_either_keywords": [["a4", "24", "desktop", "roll"]],
        "disallowed": ["workforce", "am-c"],
    },
    {
        "category": "Sublimation Commercial Qualification",
        "model": "Promotional Printing Setup",
        "query": "I am starting a promotional merchandise printing business for custom mugs and shirts. What printers do you offer?",
        "expected_either_keywords": [["f100", "f500", "sublimation", "surecolor"]],
        "disallowed": ["am-c6000", "wf-c21000"],
    },
]


def run_sublimation_audit():
    print("=" * 80)
    print("  EPSON SURECOLOR DYE-SUBLIMATION (F-SERIES) CONVERSATIONAL AUDIT BENCHMARK")
    print("=" * 80)
    print(f"Total Test Cases: {len(TEST_CASES)}\n")

    passed = 0
    failed = 0
    results = []

    for idx, test in enumerate(TEST_CASES, start=1):
        q = test["query"]
        state = ConversationState(session_id=f"audit_subli_test_{idx}")
        res = orchestrator.process_turn(q, state=state)

        reply = (res.get("reply") or res.get("message") or "").strip()
        cards = res.get("product_cards") or []
        card_ids = [str(c.get("id") or c.get("sku") or c.get("title", "")).lower() for c in cards]
        reply_l = reply.lower()

        # Keyword checks
        kw_missing = []
        for kw in test.get("expected_keywords", []):
            if kw.lower() not in reply_l and not any(kw.lower() in cid for cid in card_ids):
                kw_missing.append(kw)

        # Either-keyword checks (any one group must have at least one match)
        for either_group in test.get("expected_either_keywords", []):
            if not any(k.lower() in reply_l or any(k.lower() in cid for cid in card_ids) for k in either_group):
                kw_missing.append(f"({' OR '.join(either_group)})")

        # Disallowed keywords
        disallowed_found = []
        for dis in test.get("disallowed", []):
            if dis.lower() in reply_l:
                disallowed_found.append(dis)

        # Expected cards
        cards_missing = []
        for ec in test.get("expected_cards", []):
            if not any(ec.lower() in cid for cid in card_ids):
                cards_missing.append(ec)

        success = (len(kw_missing) == 0 and len(disallowed_found) == 0 and len(cards_missing) == 0)

        status_str = "PASS" if success else "FAIL"
        if success:
            passed += 1
        else:
            failed += 1

        print(f"[{idx:02d}] {status_str} | {test['category']} | {test['model']}")
        print(f"     Query: \"{q}\"")
        if not success:
            if kw_missing:
                print(f"     ❌ Missing Required Keywords: {kw_missing}")
            if disallowed_found:
                print(f"     ❌ Found Disallowed Keywords: {disallowed_found}")
            if cards_missing:
                print(f"     ❌ Missing Expected Cards: {cards_missing} (Found: {card_ids})")
        print(f"     Cards Delivered: {card_ids}")
        print(f"     Reply Snippet: {reply[:130].replace(chr(10), ' ')}...\n")

        results.append({
            "idx": idx,
            "category": test["category"],
            "model": test["model"],
            "query": q,
            "status": status_str,
            "cards": card_ids,
            "reply": reply,
            "errors": {
                "missing_keywords": kw_missing,
                "disallowed_found": disallowed_found,
                "missing_cards": cards_missing,
            }
        })

    rate = (passed / len(TEST_CASES)) * 100
    print("=" * 80)
    print(f"AUDIT SUMMARY: {passed}/{len(TEST_CASES)} Passed ({rate:.1f}%) | {failed} Failed")
    print("=" * 80)

    # Save structured audit results
    out_path = os.path.join(os.path.dirname(__file__), "..", "data", "sublimation_audit_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"passed": passed, "failed": failed, "rate": rate, "cases": results}, f, indent=2)
    print(f"Detailed audit results saved to: {out_path}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(run_sublimation_audit())
