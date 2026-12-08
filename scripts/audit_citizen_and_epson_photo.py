import sys
import os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import json
import logging

logging.basicConfig(level=logging.ERROR)

from domain.conversation_state import ConversationState
from agent.orchestrator import orchestrator

TEST_CASES = [
    # --- Citizen Photo Printers ---
    {
        "category": "Citizen Photo",
        "model": "Citizen CZ-01",
        "query": "How much does the Citizen CZ-01 weigh and what are its dimensions?",
        "expected_keywords": ["5.8", "kg"],
        "disallowed": ["sc-p", "workforce"],
    },
    {
        "category": "Citizen Photo",
        "model": "Citizen CZ-01",
        "query": "What is the print speed of the Citizen CZ-01 for 4x6 photos?",
        "expected_keywords": ["18.8", "second"],
        "disallowed": ["12.5 m²"],
    },
    {
        "category": "Citizen Photo",
        "model": "Citizen CX-02",
        "query": "Can the Citizen CX-02 print 6x8 photos and what is its print speed for 4x6?",
        "expected_keywords": ["8.4"],
        "disallowed": [],
    },
    {
        "category": "Citizen Photo",
        "model": "Citizen CY-02",
        "query": "I need a high capacity printer for heavy event photo booth volume. How many prints per roll does CY-02 hold?",
        "expected_keywords": ["700", "roll"],
        "disallowed": [],
    },
    {
        "category": "Citizen Photo",
        "model": "Citizen CX-02W",
        "query": "What sizes can the Citizen CX-02W print? Can it do 8x10 and 8x12?",
        "expected_keywords": ["8x10", "8x12"],
        "disallowed": [],
    },

    # --- Epson SureColor Photo Printers ---
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P700",
        "query": "What is the maximum paper width for the Epson SC-P700, and what ink set does it use?",
        "expected_keywords": ["p700", "pro10"],
        "disallowed": [],
    },
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P900",
        "query": "What cartridge capacity does the Epson SC-P900 use compared to the SC-P700?",
        "expected_keywords": ["50ml", "25ml"],
        "disallowed": [],
    },
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P5300",
        "query": "Tell me about the Epson SC-P5300 ink cartridge volume and colors.",
        "expected_keywords": ["200ml", "10"],
        "disallowed": [],
    },
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P7500",
        "query": "Which printer is recommended for 24-inch fine art museum prints with maximum Pantone coverage?",
        "expected_keywords": ["p7500", "pantone"],
        "expected_either_keywords": [["12", "24"]],
        "disallowed": [],
    },
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P9500",
        "query": "Can the Epson SC-P9500 print on fine art canvas, and what is the supported media thickness?",
        "expected_keywords": ["p9500", "canvas"],
        "disallowed": [],
    },
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P9500",
        "query": "What is the print speed of the Epson SureColor SC-P9500?",
        "expected_keywords": ["12.5", "m²"],
        "disallowed": [],
    },
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P20500",
        "query": "What is the print width and ink pack capacity of the Epson SC-P20500?",
        "expected_keywords": ["64"],
        "expected_either_keywords": [["1.6", "1600", "1,600"]],
        "disallowed": [],
    },
    {
        "category": "Epson SureColor Photo",
        "model": "Epson SC-P8500D vs SC-P9500",
        "query": "Compare the SC-P8500D and SC-P9500 for fine art photography.",
        "expected_keywords": ["p8500d", "p9500", "6", "12"],
        "disallowed": [],
    },
]

def run_audit():
    print("=" * 80)
    print("AUDITING CITIZEN AND EPSON PHOTO PRINTERS UNDER LLM ORCHESTRATION")
    print("=" * 80)
    
    passed = 0
    total = len(TEST_CASES)
    
    for i, tc in enumerate(TEST_CASES, 1):
        print(f"\n[{i}/{total}] Testing: {tc['model']} | Query: \"{tc['query']}\"")
        state = ConversationState(session_id=f"audit-{i}")
        res = orchestrator.process_turn(tc["query"], state=state)
        
        reply = res.get("message", "")
        source = res.get("source", "")
        active_pid = state.active_product_id
        reply_l = reply.lower()
        
        # Check expected keywords
        missing_kw = [kw for kw in tc.get("expected_keywords", []) if kw.lower() not in reply_l]
        for either_group in tc.get("expected_either_keywords", []):
            if not any(k.lower() in reply_l for k in either_group):
                missing_kw.append(f"({' OR '.join(either_group)})")
        found_disallowed = [kw for kw in tc.get("disallowed", []) if kw.lower() in reply_l]
        
        has_error = bool(missing_kw or found_disallowed)
        
        print(f"Source: {source} | Active Product: {active_pid}")
        print(f"Reply: {reply}")
        
        if not has_error:
            print(">>> PASS: All expected facts verified and present.")
            passed += 1
        else:
            if missing_kw:
                print(f">>> FAIL: Missing keywords: {missing_kw}")
            if found_disallowed:
                print(f">>> FAIL: Disallowed keywords found: {found_disallowed}")
                
    print("\n" + "=" * 80)
    print(f"AUDIT SUMMARY: {passed}/{total} Passed ({passed/total*100:.1f}%)")
    print("=" * 80)
    if passed < total:
        sys.exit(1)

if __name__ == "__main__":
    run_audit()
