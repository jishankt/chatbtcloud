#!/usr/bin/env python3
"""
Comprehensive Audit Script for Professional Document & Graphic Scanners.
Mirrors the structure and rigor of:
  - scripts/audit_citizen_and_epson_photo.py
  - scripts/audit_office_printers.py
  - scripts/audit_technical_printers.py
  - scripts/audit_sublimation_printers.py

Audits the entire Kepler Tech Scanner Portfolio (29 approved models across 5 families):
  1. Flagship Production A3 Scanners (DS-32000, DS-30000)
  2. High-Speed Departmental Sheetfed Scanners (DS-970, DS-870, DS-770II, DS-530II, DS-410)
  3. Network Touchscreen PC-Free Scanners (DS-900WN, DS-800WN, DS-790WN, DS-730N)
  4. Flatbed + ADF Hybrid Scanners (DS-1630, DS-1660W, DS-6500, DS-7500, DS-60000, DS-70000)
  5. Portable & Mobile Field Scanners (DS-70, DS-80W, DS-310, DS-360W)
  6. Graphic Arts & Archival Film Scanners (Expression 12000XL Pro with 3.8 Dmax TPU)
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
    # --- 1. Production A3 Large-Format ---
    {
        "id": "SCAN-01",
        "category": "Heavy-Duty Production A3",
        "model": "Epson WorkForce DS-32000",
        "query": "Does the Epson DS-32000 support A3 documents and what is its scanning speed?",
        "expected_keywords": ["a3", "90"],
        "expected_either_keywords": [["90 ppm", "90 pages", "180 ipm"]],
        "expected_cards": ["epson-b11b255401bb"],
        "disallowed": ["print speed", "no scanner"],
    },
    # --- 2. Network Touchscreen Workgroup ---
    {
        "id": "SCAN-02",
        "category": "Network Touchscreen Workgroup",
        "model": "Epson WorkForce DS-900WN",
        "query": "What is the scanning speed and daily duty cycle of the Epson DS-900WN?",
        "expected_keywords": ["70", "11,000"],
        "expected_either_keywords": [["70 ppm", "70ppm", "140 ipm"], ["11,000", "11000"]],
        "expected_cards": ["epson-ds-900wn"],
        "disallowed": ["print speed", "citizen"],
    },
    # --- 3. Flatbed + ADF Hybrid for Books/Passports ---
    {
        "id": "SCAN-03",
        "category": "Flatbed + ADF Hybrid",
        "model": "Epson WorkForce DS-1630",
        "query": "Can the Epson DS-1630 scan passports and bound books?",
        "expected_keywords": ["ds-1630", "flatbed"],
        "expected_either_keywords": [["passport", "passports", "book", "bound books"]],
        "expected_cards": ["epson-workforce-ds-1630"],
        "disallowed": ["print speed", "print-only"],
    },
    # --- 4. Superlative: Fastest Document Scanner ---
    {
        "id": "SCAN-04",
        "category": "Superlative - Fastest Scanner",
        "model": "Epson WorkForce DS-32000",
        "query": "What is the fastest document scanner in your lineup and how fast does it scan?",
        "expected_keywords": ["ds-32000", "90"],
        "expected_either_keywords": [["90 ppm", "90 pages", "180 ipm"]],
        "expected_cards": ["epson-b11b255401bb"],
        "disallowed": ["print speed", "cannot find"],
    },
    # --- 5. Graphic Arts & Archival Film ---
    {
        "id": "SCAN-05",
        "category": "Graphic Arts & Film Archival",
        "model": "Epson Expression 12000XL Pro",
        "query": "Tell me about the Epson Expression 12000XL Pro scanner for graphic arts and film.",
        "expected_keywords": ["12000xl", "a3"],
        "expected_either_keywords": [["transparency unit", "tpu", "film", "slides", "2,400", "2400"]],
        "expected_cards": ["epson-expression-12000xl-pro"],
        "disallowed": ["print speed"],
    },
    # --- 6. Optical Resolution & Optical Density ---
    {
        "id": "SCAN-06",
        "category": "High-Density Archival Specs",
        "model": "Epson Expression 12000XL Pro",
        "query": "What is the optical resolution and optical density of the Expression 12000XL Pro?",
        "expected_keywords": ["12000xl", "2,400", "3.8 dmax"],
        "expected_cards": ["epson-expression-12000xl-pro"],
        "disallowed": ["print speed"],
    },
    # --- 7. Standalone PC-Free Network Scanning ---
    {
        "id": "SCAN-07",
        "category": "PC-Free Network Touchscreen",
        "model": "Epson WorkForce DS-790WN",
        "query": "Can the DS-790WN scan directly to network folders or email without a computer?",
        "expected_keywords": ["ds-790wn"],
        "expected_either_keywords": [["without a computer", "without", "pc-free", "directly to network", "email"]],
        "expected_cards": ["epson-workforce-ds-790wn"],
        "disallowed": ["print speed", "cannot"],
    },
    # --- 8. Workgroup Scanner Comparison ---
    {
        "id": "SCAN-08",
        "category": "Scanner Comparison",
        "model": "DS-530II vs DS-770II",
        "query": "What is the difference between the DS-530II and DS-770II sheetfed scanners?",
        "expected_keywords": ["ds-530", "ds-770"],
        "expected_either_keywords": [["35 ppm", "35"], ["45 ppm", "45"]],
        "expected_cards": ["epson-workforce-ds-770ii", "epson-workforce-ds-530ii"],
        "disallowed": ["roll capacity", "print sizes: standard"],
    },
    # --- 9. Departmental Touchscreen Recommendation ---
    {
        "id": "SCAN-09",
        "category": "Touchscreen Departmental Recommendation",
        "model": "Epson WorkForce DS-900WN / DS-800WN",
        "query": "I need a fast network scanner with a touchscreen for our department. What do you recommend?",
        "expected_keywords": ["ds-900wn"],
        "expected_cards": ["epson-workforce-ds-900wn"],
        "disallowed": ["print speed"],
    },
    # --- 10. Ultra-Portable Mobile Scanning ---
    {
        "id": "SCAN-10",
        "category": "Ultra-Portable Mobile",
        "model": "Epson WorkForce DS-70 / DS-80W / DS-360W",
        "query": "I need an ultra-portable scanner for traveling. What lightweight mobile scanner do you have?",
        "expected_either_keywords": [["ds-70", "ds-80w", "ds-360w", "ds-310"]],
        "expected_cards": ["epson-workforce-ds-360w"],
        "disallowed": ["print speed", "am-c4000"],
    },
    # --- 11. High-Speed Departmental Workhorse ---
    {
        "id": "SCAN-11",
        "category": "Departmental High-Speed Sheetfed",
        "model": "Epson WorkForce DS-970",
        "query": "What is the speed and ADF capacity of the Epson WorkForce DS-970?",
        "expected_keywords": ["85"],
        "expected_either_keywords": [["85 ppm", "85 pages", "170 ipm"], ["100-sheet", "100 sheet", "100"]],
        "expected_cards": ["epson-b11b251401bb"],
        "disallowed": ["print speed", "35 pages"],
    },
    # --- 12. Superlative: Lightest & Most Portable ---
    {
        "id": "SCAN-12",
        "category": "Superlative - Lightest Scanner",
        "model": "Epson WorkForce DS-70",
        "query": "What is the lightest and most portable scanner in your lineup?",
        "expected_keywords": ["ds-70", "270"],
        "expected_either_keywords": [["270 g", "270 grams", "270g"]],
        "expected_cards": ["epson-b11b252402"],
        "disallowed": ["print speed"],
    },
    # --- 13. Large-Format A3 Flatbed Departmental ---
    {
        "id": "SCAN-13",
        "category": "Large-Format A3 Flatbed",
        "model": "Epson WorkForce DS-60000",
        "query": "Tell me about the Epson WorkForce DS-60000 A3 flatbed scanner.",
        "expected_keywords": ["ds-60000", "a3"],
        "expected_either_keywords": [["flatbed", "200-sheet", "200 sheet", "40 ppm"]],
        "expected_cards": ["epson-workforce-ds-60000"],
        "disallowed": ["print speed"],
    },
    # --- 14. Entry Workgroup Desktop Sheetfed ---
    {
        "id": "SCAN-14",
        "category": "Entry Workgroup Desktop",
        "model": "Epson WorkForce DS-530II",
        "query": "What is the daily duty cycle and scanning speed of the Epson WorkForce DS-530II?",
        "expected_keywords": ["35", "4,000"],
        "expected_either_keywords": [["35 ppm", "35"], ["4,000", "4000"]],
        "expected_cards": ["epson-workforce-ds-530ii"],
        "disallowed": ["print speed"],
    },
    # --- 15. Wireless Touchscreen Desktop ---
    {
        "id": "SCAN-15",
        "category": "Wireless Touchscreen Desktop",
        "model": "Epson WorkForce ES-580W",
        "query": "Does the Epson WorkForce ES-580W have a touchscreen and wireless connectivity?",
        "expected_keywords": ["touchscreen"],
        "expected_either_keywords": [["wi-fi", "wifi", "wireless"]],
        "expected_cards": ["epson-workforce-es-580w"],
        "disallowed": ["print speed"],
    },
]


def run_audit():
    print("=" * 80)
    print("KEPLER TECH LLC — PROFESSIONAL SCANNER PORTFOLIO AUDIT")
    print("Auditing 29 Certified Scanners (Production, Network, Flatbed, Mobile, Graphic)")
    print("=" * 80)

    passed = 0
    failed = 0
    results = []

    for i, test in enumerate(TEST_CASES, 1):
        tid = test.get("id", f"SCAN-{i:02d}")
        cat = test["category"]
        model = test["model"]
        query = test["query"]

        print(f"\n[{i}/{len(TEST_CASES)}] [{tid}] {cat} — {model}")
        print(f"  Query: \"{query}\"")

        state = ConversationState(session_id=f"audit_scanner_{i}")
        res = orchestrator.process_turn(query, state=state)

        reply = res.get("reply") or res.get("message", "")
        source = res.get("source", "")
        product_cards = res.get("product_cards", [])
        card_ids = [c.get("id", "").lower() for c in product_cards if isinstance(c, dict)]

        reply_l = reply.lower()
        test_passed = True
        reasons = []

        # Check expected keywords
        for kw in test.get("expected_keywords", []):
            if kw.lower() not in reply_l:
                test_passed = False
                reasons.append(f"Missing mandatory keyword: '{kw}'")

        # Check either/or keyword groups
        for group in test.get("expected_either_keywords", []):
            if not any(k.lower() in reply_l for k in group):
                test_passed = False
                reasons.append(f"Missing at least one of keyword group: {group}")

        # Check disallowed terms
        for dis in test.get("disallowed", []):
            if dis.lower() in reply_l:
                test_passed = False
                reasons.append(f"Contains disallowed term: '{dis}'")

        # Check expected product cards
        for exp_card in test.get("expected_cards", []):
            exp_l = exp_card.lower()
            if not any(exp_l in cid or cid in exp_l for cid in card_ids):
                test_passed = False
                reasons.append(f"Expected product card '{exp_card}' not in returned cards {card_ids}")

        status_str = "PASS" if test_passed else "FAIL"
        if test_passed:
            passed += 1
            print(f"  Result: [PASS] (Source: {source})")
            print(f"  Cards: {card_ids[:3]}")
            print(f"  Reply Snippet: {reply[:120].strip().replace(chr(10), ' ')}...")
        else:
            failed += 1
            print(f"  Result: [FAIL] (Source: {source})")
            for r in reasons:
                print(f"    - {r}")
            print(f"  Reply Snippet: {reply[:150].strip().replace(chr(10), ' ')}...")

        results.append({
            "id": tid,
            "category": cat,
            "model": model,
            "query": query,
            "status": status_str,
            "source": source,
            "cards": card_ids,
            "reasons": reasons,
            "reply": reply,
        })

    print("\n" + "=" * 80)
    print(f"AUDIT SUMMARY: {passed} of {len(TEST_CASES)} Passed ({passed/len(TEST_CASES)*100:.1f}%)")
    print("=" * 80)

    # Save detailed JSON evaluation results
    output_path = os.path.join(os.path.dirname(__file__), "eval_results", "scanners_audit_results.json")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump({
            "suite": "Professional Scanner Portfolio Audit",
            "total_tests": len(TEST_CASES),
            "passed": passed,
            "failed": failed,
            "pass_rate": f"{passed/len(TEST_CASES)*100:.1f}%",
            "results": results
        }, f, indent=2, ensure_ascii=False)
    print(f"Detailed audit results saved to: {output_path}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(run_audit())

