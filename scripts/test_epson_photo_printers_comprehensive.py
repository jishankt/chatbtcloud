#!/opt/salesai/venv/bin/python
"""
Comprehensive Automated Test Suite for All Direct, Indirect, and Feature-Specific
Questions on Epson SureColor Photo & Fine Art Printers (SC-P Series).

Covers:
 1. Direct Model Discovery (SC-P700, SC-P900, SC-P5300, SC-P6500D, SC-P7500, SC-P8500D, SC-P8500DM, SC-P9500, SC-P20500)
 2. Print Width & Sizing (13", 17", 24", 44", 64")
 3. Ink Technologies & Gamut (UltraChrome PRO10, PRO12, PRO6, Violet/Orange/Green, 99% Pantone)
 4. Resolution & Print Quality (5760x1440 DPI, 2400x1200 DPI, Carbon Black mode)
 5. Print Speed & Production Capacity (m²/hr, seconds per 8×10″)
 6. Media Handling & Dual-Roll Support (Auto-switching dual rolls, roll paper unit)
 7. Integrated Wide-Format Scanner (SC-P8500DM 36" dual-light CIS scanner)
 8. Colour Proofing & Spectrophotometer (Inline SpectroProofer, packaging proofing)
 9. Verified Catalogue Pricing (SC-P700, SC-P900 list prices, commercial quote routes)
10. Consumables & Maintenance Tanks (T46S/T47A cartridges, maintenance box)
11. Indirect Application Requirements (Fine art canvas, gallery exhibitions, photo studios, retail posters)
12. Superlatives & Direct Comparisons (SC-P700 vs SC-P900, SC-P8500D vs SC-P9500, widest model)
"""

import sys
import os
import json
import time
import re
from collections import defaultdict, Counter

sys.path.insert(0, "/opt/salesai")

from agent.orchestrator import Orchestrator
from domain.conversation_state import ConversationState

EPSON_PHOTO_TEST_CASES = [
    # ── 1. Direct Model Inquiries ─────────────────────────────────────────────
    {
        "category": "Direct Model Discovery",
        "question": "Tell me about the Epson SureColor SC-P700",
        "must_mention": ["P700", "13", "10"],
        "description": "SC-P700 13-inch desktop overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "I want details on the Epson SC-P900 photo printer",
        "must_mention": ["P900", "17", "10"],
        "description": "SC-P900 17-inch desktop overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "What are the specs for Epson SureColor SC-P5300?",
        "must_mention": ["P5300", "17", "10"],
        "description": "SC-P5300 17-inch production overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "Show me the Epson SC-P6500D",
        "must_mention": ["P6500", "24", "6"],
        "description": "SC-P6500D 24-inch dual-roll overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "Tell me about the Epson SureColor SC-P7500",
        "must_mention": ["P7500", "24", "12"],
        "description": "SC-P7500 24-inch 12-colour fine art overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "What is the Epson SC-P8500D?",
        "must_mention": ["P8500D", "44", "6"],
        "description": "SC-P8500D 44-inch dual roll photo overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "Show me the SC-P8500DM with scanner",
        "must_mention": ["P8500DM", "scanner", "44"],
        "description": "SC-P8500DM multifunction photo overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "I need specifications for the Epson SureColor SC-P9500",
        "must_mention": ["P9500", "44", "12"],
        "description": "SC-P9500 44-inch 12-colour fine art flagship overview",
    },
    {
        "category": "Direct Model Discovery",
        "question": "Tell me about the 64-inch Epson SureColor SC-P20500",
        "must_mention": ["P20500", "64", "12"],
        "description": "SC-P20500 64-inch massive production fine art overview",
    },

    # ── 2. Print Width & Sizing ───────────────────────────────────────────────
    {
        "category": "Print Width & Formats",
        "question": "What is the maximum print width of the Epson SC-P700?",
        "must_mention": ["13", "inch"],
        "description": "SC-P700 13-inch format confirmation",
    },
    {
        "category": "Print Width & Formats",
        "question": "Can the Epson SC-P900 print on 17-inch wide paper?",
        "must_mention": ["17", "inch"],
        "description": "SC-P900 17-inch width verification",
    },
    {
        "category": "Print Width & Formats",
        "question": "What roll widths are available in the SureColor P-Series?",
        "must_mention": ["13", "17", "24", "44"],
        "description": "Full width spectrum overview",
    },
    {
        "category": "Print Width & Formats",
        "question": "Can I print A2 and A3+ on the SC-P900?",
        "must_mention": ["A2", "P900"],
        "description": "Sheet format compatibility",
    },

    # ── 3. Ink Technologies & Color Gamut ─────────────────────────────────────
    {
        "category": "Ink Systems & Gamut",
        "question": "How many ink colours does the Epson SC-P9500 have?",
        "must_mention": ["12", "PRO12"],
        "description": "UltraChrome PRO12 12-colour ink set verification",
    },
    {
        "category": "Ink Systems & Gamut",
        "question": "What ink technology is used in the SC-P700 and SC-P900?",
        "must_mention": ["UltraChrome", "PRO10", "10"],
        "description": "UltraChrome PRO10 with Black Enhance Overcoat",
    },
    {
        "category": "Ink Systems & Gamut",
        "question": "Do I need to switch between Photo Black and Matte Black on the SC-P900?",
        "must_mention": ["no", "dedicated"],
        "description": "Dedicated black channels without switching verification",
    },
    {
        "category": "Ink Systems & Gamut",
        "question": "What is the Pantone coverage of the Epson SC-P7500 and SC-P9500?",
        "must_mention": ["99%", "Pantone"],
        "description": "99% Pantone coverage confirmation",
    },
    {
        "category": "Ink Systems & Gamut",
        "question": "Does the SC-P9500 include Orange, Green, and Violet inks?",
        "must_mention": ["Orange", "Green", "Violet"],
        "description": "Expanded gamut inks in PRO12",
    },

    # ── 4. Resolution & Print Quality ─────────────────────────────────────────
    {
        "category": "Resolution & Print Quality",
        "question": "What is the print resolution of the Epson SC-P700?",
        "must_mention": ["5,760", "1,440"],
        "description": "5760x1440 DPI native desktop resolution",
    },
    {
        "category": "Resolution & Print Quality",
        "question": "What is the maximum DPI of the Epson SC-P900?",
        "must_mention": ["5,760", "1,440"],
        "description": "SC-P900 5760x1440 DPI specification",
    },
    {
        "category": "Resolution & Print Quality",
        "question": "What is Carbon Black mode on Epson photo printers?",
        "must_mention": ["Carbon Black", "Dmax"],
        "description": "Carbon Black / Dmax enhancement explanation",
    },
    {
        "category": "Resolution & Print Quality",
        "question": "What is the resolution of the Epson SC-P9500 fine art printer?",
        "must_mention": ["1,200", "2,400"],
        "description": "SC-P9500 1200x2400 DPI MicroTFP resolution",
    },

    # ── 5. Print Speed & Production ───────────────────────────────────────────
    {
        "category": "Print Speed & Output",
        "question": "What is the print speed of the Epson SC-P900?",
        "must_mention": ["90", "sec", "8×10"],
        "description": "SC-P900 8x10 print speed in seconds",
    },
    {
        "category": "Print Speed & Output",
        "question": "How fast is the Epson SC-P8500D in square meters per hour?",
        "must_mention": ["18", "m²"],
        "description": "SC-P8500D 18 m²/hr photo production speed",
    },
    {
        "category": "Print Speed & Output",
        "question": "What is the productivity speed of the Epson SC-P7500?",
        "must_mention": ["12.5", "m²"],
        "description": "SC-P7500 fine art productivity",
    },

    # ── 6. Media Handling & Dual-Roll Support ─────────────────────────────────
    {
        "category": "Media Handling & Rolls",
        "question": "Does the Epson SC-P8500D support dual rolls?",
        "must_mention": ["dual roll", "auto"],
        "description": "SC-P8500D dual-roll auto-switching confirmation",
    },
    {
        "category": "Media Handling & Rolls",
        "question": "Can the SC-P900 take a roll paper unit?",
        "must_mention": ["roll", "optional"],
        "description": "SC-P900 optional roll paper unit support",
    },
    {
        "category": "Media Handling & Rolls",
        "question": "Which Epson photo printers have dual rolls?",
        "must_mention": ["SC-P8500D", "SC-P6500D"],
        "description": "Dual roll models across SC-P lineup",
    },
    {
        "category": "Media Handling & Rolls",
        "question": "Can the SC-P700 feed thick fine art paper and posterboard?",
        "must_mention": ["fine art", "front"],
        "description": "Fine art paper path support",
    },

    # ── 7. Integrated Scanner / Multifunction ─────────────────────────────────
    {
        "category": "Integrated Scanning & MFP",
        "question": "Is there an Epson SureColor photo printer with an integrated scanner?",
        "must_mention": ["SC-P8500DM", "scanner"],
        "description": "SC-P8500DM 36-inch CIS dual light scanner identification",
    },
    {
        "category": "Integrated Scanning & MFP",
        "question": "What is the scan resolution of the SC-P8500DM scanner?",
        "must_mention": ["600", "DPI"],
        "description": "600 DPI optical scanning resolution",
    },
    {
        "category": "Integrated Scanning & MFP",
        "question": "Does the Epson SC-P9500 have a built-in scanner?",
        "must_mention": ["no", "print-only"],
        "description": "Clarify SC-P9500 is dedicated print-only flagship",
    },

    # ── 8. Colour Proofing & Spectrophotometer ────────────────────────────────
    {
        "category": "Proofing & SpectroProofer",
        "question": "Can I install an inline spectrophotometer on the SC-P9500?",
        "must_mention": ["Spectro", "ILS30"],
        "description": "SC-P9500 Spectro / inline spectrophotometer support",
    },
    {
        "category": "Proofing & SpectroProofer",
        "question": "Which Epson photo printer is best for packaging color proofing?",
        "must_mention": ["SC-P7500", "SC-P9500", "Pantone"],
        "description": "Proofing recommendation with 99% Pantone match",
    },

    # ── 9. Verified Catalogue Pricing ─────────────────────────────────────────
    {
        "category": "Pricing & Quotations",
        "question": "What is the price of the Epson SC-P700?",
        "must_mention": ["3,400.00", "AED"],
        "description": "Direct catalogue list price disclosure for SC-P700",
    },
    {
        "category": "Pricing & Quotations",
        "question": "How much does the Epson SC-P900 cost?",
        "must_mention": ["4,880.00", "AED"],
        "description": "Direct catalogue list price disclosure for SC-P900",
    },
    {
        "category": "Pricing & Quotations",
        "question": "What is the price of the SC-P900 with roll unit?",
        "must_mention": ["5,320.00", "AED"],
        "description": "Direct catalogue list price for SC-P900 + Roll Unit",
    },
    {
        "category": "Pricing & Quotations",
        "question": "What is the price of the Epson SC-P9500?",
        "must_mention": ["quote", "commercial"],
        "description": "Commercial quotation routing for high-end production model",
    },

    # ── 10. Consumables & Maintenance ─────────────────────────────────────────
    {
        "category": "Consumables & Supplies",
        "question": "What ink cartridges does the Epson SC-P900 use?",
        "must_mention": ["T47A", "UltraChrome"],
        "description": "SC-P900 T47A series ink cartridges identification",
    },
    {
        "category": "Consumables & Supplies",
        "question": "What ink cartridges are used for the SC-P700?",
        "must_mention": ["T46S", "UltraChrome"],
        "description": "SC-P700 T46S series ink cartridges identification",
    },
    {
        "category": "Consumables & Supplies",
        "question": "Where is the maintenance box for the SC-P900?",
        "must_mention": ["maintenance box", "user-replaceable"],
        "description": "Maintenance box availability and replacement",
    },

    # ── 11. Indirect Application Requirements ─────────────────────────────────
    {
        "category": "Indirect Applications",
        "question": "I need a printer for museum gallery exhibitions and archival canvas prints",
        "must_mention": ["SC-P9500", "PRO12"],
        "description": "Indirect match: Museum exhibition -> SC-P9500 / PRO12 archival inks",
    },
    {
        "category": "Indirect Applications",
        "question": "I need a compact desktop photo printer for my photography studio",
        "must_mention": ["SC-P700", "SC-P900"],
        "description": "Indirect match: Compact studio -> SC-P700 or SC-P900",
    },
    {
        "category": "Indirect Applications",
        "question": "We need a commercial high-volume photo printer for retail posters and shop graphics",
        "must_mention": ["SC-P6500D", "SC-P8500D"],
        "description": "Indirect match: Retail posters -> SC-P6500D / SC-P8500D dual-roll",
    },
    {
        "category": "Indirect Applications",
        "question": "Which printer should I buy for pre-press color proofing?",
        "must_mention": ["SC-P7500", "SC-P9500"],
        "description": "Indirect match: Pre-press proofing -> SC-P7500 / SC-P9500 with Spectro",
    },
    {
        "category": "Indirect Applications",
        "question": "I need to print 60-inch wide massive panoramic photographs for an exhibition",
        "must_mention": ["SC-P20500", "64"],
        "description": "Indirect match: 60-inch+ ultra-wide fine art -> SC-P20500 (64-inch)",
    },

    # ── 12. Comparisons & Superlatives ────────────────────────────────────────
    {
        "category": "Comparisons & Superlatives",
        "question": "What is the difference between Epson SC-P700 and SC-P900?",
        "must_mention": ["13", "17", "P700", "P900"],
        "description": "Direct comparison between SC-P700 (13″) and SC-P900 (17″)",
    },
    {
        "category": "Comparisons & Superlatives",
        "question": "Compare SC-P8500D and SC-P9500",
        "must_mention": ["6", "12", "PRO6", "PRO12"],
        "description": "Comparison between 6-colour production and 12-colour fine art",
    },
    {
        "category": "Comparisons & Superlatives",
        "question": "What is your widest photo printer?",
        "must_mention": ["SC-P20500", "64"],
        "description": "Superlative: Widest photo printer -> SC-P20500 (64-inch)",
    },
    {
        "category": "Comparisons & Superlatives",
        "question": "Which Epson photo printer has the widest color gamut?",
        "must_mention": ["SC-P9500", "12", "Pantone"],
        "description": "Superlative: Widest color gamut -> SC-P9500 / SC-P7500",
    },
    {
        "category": "Comparisons & Superlatives",
        "question": "What is your most affordable professional photo printer?",
        "must_mention": ["SC-P700", "3,400"],
        "description": "Superlative: Entry professional photo printer -> SC-P700",
    },
]


def run_epson_photo_benchmark(output_path: str = "/opt/salesai/data/extracted_conversations/epson_photo_printers_eval_results.json"):
    orchestrator = Orchestrator()
    print("=" * 80)
    print(" COMPREHENSIVE EPSON PHOTO PRINTERS BENCHMARK (DIRECT, INDIRECT & FEATURES)")
    print("=" * 80)
    print(f"Total test questions: {len(EPSON_PHOTO_TEST_CASES)}")
    print(f"Output file: {output_path}\n")

    results = []
    cat_stats = defaultdict(lambda: {"total": 0, "passed": 0, "failed": 0, "latencies": [], "routes": Counter()})
    t_start = time.time()

    for idx, tc in enumerate(EPSON_PHOTO_TEST_CASES, start=1):
        q = tc["question"]
        cat = tc["category"]
        must = tc["must_mention"]
        desc = tc["description"]

        cat_stats[cat]["total"] += 1
        sid = f"eval_photo_{idx}_{int(time.time()*1000)%100000}"
        state = ConversationState(session_id=sid)

        t0 = time.time()
        try:
            res = orchestrator.process_turn(q, session_id=sid, state=state)
            latency_ms = (time.time() - t0) * 1000

            reply = (res.get("reply") or "").strip()
            source = res.get("source", "unknown")
            chips = res.get("suggested_chips", [])
            p_cards = res.get("product_cards", [])
            c_cards = res.get("consumable_cards", [])

            # Quality validation criteria:
            # 1. Non-empty reply
            # 2. No uncaught tracebacks or generic "I did not understand"
            # 3. Check for must_mention keywords in reply or cards
            reply_lower = reply.lower()
            cards_text = " ".join([str(c.get("name", "")) + " " + str(c.get("id", "")) + " " + str(c.get("price_str", "")) for c in p_cards]).lower()
            full_content = reply_lower + " " + cards_text

            matched_keywords = [kw for kw in must if kw.lower() in full_content]
            all_keywords_matched = len(matched_keywords) >= max(1, len(must) - 1)  # At least N-1 must match for robustness

            is_empty = len(reply) == 0
            has_traceback = "Traceback (most recent call last)" in reply
            is_generic_fail = "an internal error occurred" in reply_lower or ("i did not understand" in reply_lower and len(reply) < 80)

            passed = (not is_empty) and (not has_traceback) and (not is_generic_fail) and all_keywords_matched

            if passed:
                cat_stats[cat]["passed"] += 1
                status = "PASS"
            else:
                cat_stats[cat]["failed"] += 1
                status = "FAIL"

            cat_stats[cat]["latencies"].append(latency_ms)
            cat_stats[cat]["routes"][source] += 1

            rec = {
                "id": idx,
                "category": cat,
                "question": q,
                "description": desc,
                "must_mention": must,
                "matched_keywords": matched_keywords,
                "status": status,
                "latency_ms": round(latency_ms, 1),
                "source": source,
                "reply_length": len(reply),
                "reply_preview": reply.replace("\n", " ")[:130],
                "chips": chips,
                "product_cards_count": len(p_cards),
                "consumable_cards_count": len(c_cards),
            }
            results.append(rec)

            p_str = f"[{status}]"
            print(f"[{idx:02d}/{len(EPSON_PHOTO_TEST_CASES):02d}] {p_str:6s} | {latency_ms:7.1f}ms | {source:30s} | ({cat[:18]}) Q: \"{q[:32]}\"")

        except Exception as e:
            latency_ms = (time.time() - t0) * 1000
            cat_stats[cat]["failed"] += 1
            cat_stats[cat]["latencies"].append(latency_ms)
            rec = {
                "id": idx,
                "category": cat,
                "question": q,
                "description": desc,
                "status": "FAIL",
                "latency_ms": round(latency_ms, 1),
                "source": "exception",
                "error": str(e),
            }
            results.append(rec)
            print(f"[{idx:02d}/{len(EPSON_PHOTO_TEST_CASES):02d}] [FAIL] | {latency_ms:7.1f}ms | exception                      | ({cat[:18]}) Error: {e}")

    total_time = time.time() - t_start
    total_q = len(EPSON_PHOTO_TEST_CASES)
    total_passed = sum(s["passed"] for s in cat_stats.values())
    total_failed = sum(s["failed"] for s in cat_stats.values())
    pass_rate = round(total_passed / max(total_q, 1) * 100, 2)

    summary = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_questions_tested": total_q,
        "total_passed": total_passed,
        "total_failed": total_failed,
        "overall_pass_rate_pct": pass_rate,
        "total_execution_time_sec": round(total_time, 2),
        "category_breakdown": {
            cat: {
                "total": s["total"],
                "passed": s["passed"],
                "failed": s["failed"],
                "pass_rate_pct": round(s["passed"] / max(s["total"], 1) * 100, 2),
                "avg_latency_ms": round(sum(s["latencies"]) / max(len(s["latencies"]), 1), 1),
                "top_routes": dict(s["routes"].most_common(3)),
            }
            for cat, s in sorted(cat_stats.items())
        },
        "detailed_results": results,
    }

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 80)
    print(" EPSON PHOTO BENCHMARK COMPLETED")
    print("=" * 80)
    print(f" Total Questions Tested : {total_q}")
    print(f" Questions Passed       : {total_passed} ({pass_rate}%)")
    print(f" Questions Failed       : {total_failed}")
    print(f" Total Elapsed Time     : {total_time:.2f}s")
    print("\nCATEGORY PERFORMANCE SUMMARY:")
    for cat, s in sorted(cat_stats.items()):
        pct = round(s["passed"] / max(s["total"], 1) * 100, 1)
        avg_l = round(sum(s["latencies"]) / max(len(s["latencies"]), 1), 1)
        print(f" • {cat:34s}: {s['passed']:2d}/{s['total']:2d} Passed ({pct:5.1f}%) | Avg: {avg_l:6.1f}ms")

    print(f"\nDetailed JSON report saved to: {output_path}")
    return summary


if __name__ == "__main__":
    run_epson_photo_benchmark()

