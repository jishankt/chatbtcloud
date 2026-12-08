#!/usr/bin/env python3
"""
Comprehensive Audit Script for Epson Technical CAD & GIS Plotters (SureColor T-Series).
Mirrors the structure and rigor of scripts/audit_citizen_and_epson_photo.py and scripts/audit_office_printers.py.
Verifies blueprint print speeds, dual-roll handling, integrated scanning (MFP),
UltraChrome XD/XD2/XD3 ink sets, and architectural qualification flows.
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
    # --- 24-inch (A1) Entry Technical Plotters ---
    {
        "category": "Technical 24-inch (A1)",
        "model": "Epson SureColor SC-T3100",
        "query": "What is the maximum paper width and resolution of the Epson SC-T3100?",
        "expected_keywords": ["24", "2,400"],
        "disallowed": ["citizen", "sc-p", "workforce"],
    },
    {
        "category": "Technical 24-inch (A1)",
        "model": "Epson SureColor SC-T3100",
        "query": "What ink technology does the Epson SC-T3100 use and how fast is it for A1 drawings?",
        "expected_keywords": ["ultrachrome xd"],
        "expected_either_keywords": [["34", "a1"]],
        "disallowed": ["dye-sub", "citizen"],
    },

    # --- 36-inch (A0) Standalone & MFP Technical Plotters ---
    {
        "category": "Technical 36-inch (A0)",
        "model": "Epson SureColor SC-T5100",
        "query": "What size drawings can the Epson SC-T5100 print?",
        "expected_either_keywords": [["36", "a0"]],
        "disallowed": ["citizen"],
    },
    {
        "category": "Technical 36-inch (A0) MFP",
        "model": "Epson SureColor SC-T5100M",
        "query": "Does the Epson SC-T5100M have an integrated scanner?",
        "expected_keywords": ["scan"],
        "expected_either_keywords": [["600", "integrated", "3-in-1", "scanner"]],
        "disallowed": ["citizen"],
    },
    {
        "category": "Technical 36-inch (A0) Production",
        "model": "Epson SureColor SC-T5405",
        "query": "What ink cartridge capacities are available for the Epson SC-T5405?",
        "expected_keywords": ["110", "350", "700"],
        "disallowed": ["citizen"],
    },
    {
        "category": "Technical 36-inch (A0) MFP",
        "model": "Epson SureColor SC-T5400M",
        "query": "Tell me about the Epson SC-T5400M multifunction plotter capabilities.",
        "expected_keywords": ["36"],
        "expected_either_keywords": [["scanner", "scan", "multifunction"]],
        "disallowed": ["citizen"],
    },

    # --- High-Speed Production Dual-Roll Plotters (T3700 / T5700 / T7700) ---
    {
        "category": "Production Dual-Roll 24-inch",
        "model": "Epson SureColor SC-T3700D",
        "query": "Can the Epson SC-T3700D load two rolls of paper automatically?",
        "expected_keywords": ["roll"],
        "expected_either_keywords": [["two", "dual", "2"]],
        "disallowed": ["citizen"],
    },
    {
        "category": "Production Dual-Roll 36-inch (Fastest)",
        "model": "Epson SureColor SC-T5700D",
        "query": "What is the fastest CAD plotter in your lineup and what is its print speed?",
        "expected_keywords": ["sc-t5700d", "16"],
        "disallowed": ["citizen"],
    },
    {
        "category": "Production Dual-Roll 36-inch",
        "model": "Epson SureColor SC-T5700D Inks",
        "query": "What ink set does the Epson SC-T5700D use?",
        "expected_keywords": ["xd3"],
        "expected_either_keywords": [["red", "ultrachrome"]],
        "disallowed": ["citizen"],
    },
    {
        "category": "Production Dual-Roll 44-inch",
        "model": "Epson SureColor SC-T7700D",
        "query": "What is the maximum paper width of the Epson SC-T7700D?",
        "expected_keywords": ["44"],
        "disallowed": ["citizen"],
    },
    {
        "category": "Production Dual-Roll 44-inch Bulk Inks",
        "model": "Epson SureColor SC-T7700DL",
        "query": "Tell me about the Epson SC-T7700DL ink pack system.",
        "expected_keywords": ["1.6"],
        "expected_either_keywords": [["pack", "rips", "xd3", "liter"]],
        "disallowed": ["citizen"],
    },

    # --- Head-to-Head Comparison ---
    {
        "category": "CAD Comparison",
        "model": "SC-T3100 vs SC-T5100",
        "query": "Compare the Epson SC-T3100 and SC-T5100 for architectural CAD printing.",
        "expected_keywords": ["t3100", "t5100"],
        "disallowed": ["citizen"],
    },

    # --- Qualification Flowchart ---
    {
        "category": "CAD Qualification Flowchart",
        "model": "Architectural A1 Plotter",
        "query": "I need an A1 plotter for architectural line drawings and CAD blueprints.",
        "expected_keywords": ["a1"],
        "expected_cards": ["epson-sc-t3100"],
        "disallowed": ["cz-01", "photo booth"],
    },

    # --- Warranty & Reliability ---
    {
        "category": "Warranty & Support",
        "model": "Epson SureColor SC-T3100 Warranty",
        "query": "What is the warranty coverage for the Epson SC-T3100?",
        "expected_keywords": ["12"],
        "expected_either_keywords": [["on-site", "warranty", "service", "month"]],
        "disallowed": ["citizen"],
    },
]

def run_audit():
    print("=" * 80)
    print("AUDITING EPSON TECHNICAL CAD & GIS PLOTTERS UNDER LLM ORCHESTRATION")
    print("=" * 80)

    passed = 0
    total = len(TEST_CASES)

    for i, tc in enumerate(TEST_CASES, 1):
        print(f"\n[{i:02d}/{total:02d}] Testing: {tc['model']} | Query: \"{tc['query']}\"")
        state = ConversationState(session_id=f"audit-technical-{i}")
        res = orchestrator.process_turn(tc["query"], state=state)

        reply = res.get("reply") or res.get("message", "")
        source = res.get("source", "")
        cards = res.get("product_cards", [])
        card_ids = [c.get("id") or c.get("title") for c in cards]
        reply_l = reply.lower()

        # Check expected keywords
        missing_kw = [kw for kw in tc.get("expected_keywords", []) if kw.lower() not in reply_l]

        # Check either/or keywords
        missing_either = []
        for either_set in tc.get("expected_either_keywords", []):
            if not any(k.lower() in reply_l for k in either_set):
                missing_either.append(f"one of {either_set}")

        # Check expected product cards
        missing_cards = [c for c in tc.get("expected_cards", []) if not any(c.lower() in str(cid).lower() for cid in card_ids)]

        found_disallowed = [kw for kw in tc.get("disallowed", []) if kw.lower() in reply_l]

        has_error = bool(missing_kw or missing_either or missing_cards or found_disallowed)

        print(f"Source: {source} | Product Cards: {card_ids}")
        print(f"Reply: {reply[:180].replace(chr(10), ' ')}...")

        if not has_error:
            print(">>> PASS: All expected facts verified and present.")
            passed += 1
        else:
            if missing_kw:
                print(f">>> FAIL: Missing keywords: {missing_kw}")
            if missing_either:
                print(f">>> FAIL: Missing either keywords: {missing_either}")
            if missing_cards:
                print(f">>> FAIL: Missing product cards: {missing_cards}")
            if found_disallowed:
                print(f">>> FAIL: Disallowed keywords found: {found_disallowed}")

    print("\n" + "=" * 80)
    print(f"TECHNICAL PLOTTERS AUDIT SUMMARY: {passed}/{total} Passed ({passed/total*100:.1f}%)")
    print("=" * 80)
    return passed, total

if __name__ == "__main__":
    passed, total = run_audit()
    if passed < total:
        sys.exit(1)

