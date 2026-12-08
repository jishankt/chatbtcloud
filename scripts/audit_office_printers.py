
#!/usr/bin/env python3
"""
Comprehensive Audit Script for Epson Office & Enterprise Printers.
Mirrors the structure and rigor of scripts/audit_citizen_and_epson_photo.py.
Verifies print speeds, ink yields, paper formats, scanning capabilities,
Heat-Free PrecisionCore advantages, and multi-turn flowchart recommendations.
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
    # --- WorkForce Pro A4 Desktop / Workgroup ---
    {
        "category": "Office A4 RIPS / Desktop",
        "model": "Epson WorkForce Pro WF-C5890 DWF",
        "query": "What is the print speed and FPOT of the Epson WF-C5890?",
        "expected_keywords": ["25", "ppm"],
        "disallowed": ["citizen", "sc-p", "cx-02"],
    },
    {
        "category": "Office A4 RIPS / Desktop",
        "model": "Epson WorkForce Pro WF-C5890 DWF",
        "query": "How many pages can the Epson WF-C5890 print before changing ink?",
        "expected_keywords": ["10,000", "5,000"],
        "disallowed": ["citizen", "roll", "ribbon"],
    },
    {
        "category": "Office A4 RIPS / Desktop",
        "model": "Epson WorkForce Pro EM-C800",
        "query": "What is the ink yield of the Epson EM-C800 and does it have an ADF?",
        "expected_keywords": ["50,000", "20,000"],
        "disallowed": ["citizen", "t49n"],
    },

    # --- WorkForce Pro A3+ High-Yield RIPS ---
    {
        "category": "Office A3+ High-Yield RIPS",
        "model": "Epson WorkForce Pro WF-C878R DWF",
        "query": "What is the maximum paper size and ink bag yield of the Epson WF-C878R?",
        "expected_keywords": ["a3"],
        "expected_either_keywords": [["20,000", "86,000"]],
        "disallowed": ["citizen", "cx-02w"],
    },
    {
        "category": "Office A3+ High-Yield RIPS",
        "model": "Epson WorkForce Pro WF-C879R DWF",
        "query": "How many pages can the Epson WF-C879R print on a single set of ink bags?",
        "expected_keywords": ["86,000", "50,000"],
        "disallowed": ["citizen", "sublimation"],
    },
    {
        "category": "Office A3+ High-Yield RIPS",
        "model": "Epson WF-C878R vs WF-C879R",
        "query": "Compare the Epson WF-C878R and WF-C879R for high volume A3 printing.",
        "expected_keywords": ["c878r", "c879r"],
        "disallowed": ["citizen", "sc-t"],
    },

    # --- WorkForce Enterprise Line-Head Inkjet (AM-C & WF-C Series) ---
    {
        "category": "Office Enterprise Line-Head",
        "model": "Epson WorkForce Enterprise AM-C4000",
        "query": "What is the print speed of the Epson AM-C4000?",
        "expected_keywords": ["40", "ppm"],
        "disallowed": ["citizen", "dye-sub"],
    },
    {
        "category": "Office Enterprise Line-Head",
        "model": "Epson WorkForce Enterprise AM-C5000",
        "query": "What is the print speed of the Epson WorkForce Enterprise AM-C5000?",
        "expected_keywords": ["50", "ppm"],
        "disallowed": ["citizen", "cz-01"],
    },
    {
        "category": "Office Enterprise Line-Head",
        "model": "Epson WorkForce Enterprise AM-C6000",
        "query": "Tell me about the print speed and technology of the Epson AM-C6000.",
        "expected_keywords": ["60", "ppm"],
        "disallowed": ["citizen", "sc-p"],
    },
    {
        "category": "Office Enterprise Line-Head",
        "model": "Epson WorkForce Enterprise WF-C21000 D4TW",
        "query": "What is the print speed of the Epson WorkForce Enterprise WF-C21000?",
        "expected_keywords": ["100", "ppm"],
        "disallowed": ["citizen", "photo booth"],
    },
    {
        "category": "Office Enterprise Line-Head",
        "model": "Epson WorkForce Enterprise AM-C400 & AM-C550",
        "query": "What are the print speeds of the compact enterprise AM-C400 and AM-C550?",
        "expected_keywords": ["40", "55"],
        "disallowed": ["citizen"],
    },

    # --- Flowchart Qualification & Requirements Matching ---
    {
        "category": "Office Qualification Flowchart",
        "model": "A4 Mid-Volume Multi-Function",
        "query": "Mostly A4 office documents, invoices, contracts, and forms. We need to scan around 50–100 pages per day",
        "expected_keywords": ["a4"],
        "expected_cards": ["epson-wf-c5890-dwf"],
        "disallowed": ["sc-t", "citizen", "photo"],
    },
    {
        "category": "Office Qualification Flowchart",
        "model": "A3 High-Volume Enterprise",
        "query": "I need a high volume A3 office printer for a large enterprise printing 1,500 pages per day with stapling options",
        "expected_keywords": ["am-c5000"],
        "expected_cards": ["epson-am-c5000"],
        "disallowed": ["cz-01", "sc-f100", "photo"],
    },
    {
        "category": "Office Technology Advantage",
        "model": "Heat-Free PrecisionCore vs Laser",
        "query": "What are the benefits of Epson Heat-Free technology for office printing?",
        "expected_keywords": ["heat-free"],
        "disallowed": ["sublimation", "citizen"],
    },
]

def run_audit():
    print("=" * 80)
    print("AUDITING EPSON OFFICE & ENTERPRISE PRINTERS UNDER LLM ORCHESTRATION")
    print("=" * 80)

    passed = 0
    total = len(TEST_CASES)

    for i, tc in enumerate(TEST_CASES, 1):
        print(f"\n[{i:02d}/{total:02d}] Testing: {tc['model']} | Query: \"{tc['query']}\"")
        state = ConversationState(session_id=f"audit-office-{i}")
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
        
        found_disallowed = [kw for kw in tc["disallowed"] if kw.lower() in reply_l]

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
    print(f"OFFICE PRINTERS AUDIT SUMMARY: {passed}/{total} Passed ({passed/total*100:.1f}%)")
    print("=" * 80)
    return passed, total

if __name__ == "__main__":
    passed, total = run_audit()
    if passed < total:
        sys.exit(1)

