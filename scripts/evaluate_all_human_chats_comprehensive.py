"""
Comprehensive Evaluation Suite for All Human Customer Chats.
Evaluates:
- Chats 01 to 18: Standard Golden Multi-Turn Human Benchmark (Office, Citizen Photo, Dye-Sublimation, Technical CAD, Consumables, Multilingual Arabic/Hinglish/Malayalam, Guardrails)
- Chats 19 to 23: Real Human Production Audit Sessions (Artwork Startup, 5K Scanners, CAD Business Startup, 5K Mono Duty Cycle Match, Media Thickness & Single-Quote Dimensions)

Generates:
- JSON evaluation output at data/eval_results/all_human_chats_eval_results.json
"""

import json
import os
import sys
import time
import uuid
from typing import Dict, Any, List

# Ensure repository root is on path
repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

from agent.orchestrator import Orchestrator
from domain.conversation_state import ConversationState

ALL_HUMAN_CHATS = [
    # ── Category 1: Office Printers (A4 / A3) ──────────────────────────────────
    {
        "id": "chat_01",
        "title": "Chat 1: A3 office, wrong volume, then correction",
        "category": "Office printers (A4 / A3)",
        "turns": [
            "hi",
            "need a3 printer for office",
            "its 40",
            "sorry i meant 400 per day",
            "both models have scan?",
        ],
        "pass_criteria": "Accepts 40 without re-asking, updates to 400 pages/day, answers scanner support for both models.",
        "eval_fn": lambda history, state: (
            len(history) == 5
            and any("400" in t["reply"] or "c878" in t["reply"].lower() or "c879" in t["reply"].lower() or "department" in t["reply"].lower() for t in history[3:])
            and any("scan" in history[4]["reply"].lower() for t in [history[4]])
        )
    },
    {
        "id": "chat_02",
        "title": "Chat 2: A4 office, budget and comparison",
        "category": "Office printers (A4 / A3)",
        "turns": [
            "i want a4 colour printer with scanner",
            "50 pages a day",
            "which is cheaper",
            "compare first two",
            "ok give quote for the second",
        ],
        "pass_criteria": "Quotes verified catalogue price or sales-desk redirect; compares models accurately without hallucinating.",
        "eval_fn": lambda history, state: (
            len(history) == 5
            and any("5890" in t["reply"].lower() or "wf-c5890" in t["reply"].lower() for t in history)
            and "hp" not in history[2]["reply"].lower()
        )
    },
    {
        "id": "chat_03",
        "title": "Chat 3: 40 ppm vs 40 pages",
        "category": "Office printers (A4 / A3)",
        "turns": [
            "a3 office",
            "40 ppm",
            "how many pages per day is it good for",
            "and the c878r?",
        ],
        "pass_criteria": "'40 ppm' treated as speed, duty cycle explained, turn 4 switches to C878R.",
        "eval_fn": lambda history, state: (
            len(history) == 4
            and any("ppm" in history[1]["reply"].lower() or "am-c4000" in history[1]["reply"].lower() or "pages" in history[1]["reply"].lower() for t in [history[1]])
            and any("c878" in history[3]["reply"].lower() or "878" in history[3]["reply"].lower() for t in [history[3]])
        )
    },

    # ── Category 2: Dye-Sublimation (Epson SureColor F-Series) ─────────────────
    {
        "id": "chat_04",
        "title": "Chat 4: F100 consumables with typos",
        "category": "Dye-Sublimation (SureColor F100)",
        "turns": [
            "i need f100 consubales",
            "price?",
            "any other ink for it",
            "what paper size it supports",
        ],
        "pass_criteria": "Recognizes 'consubales' typo, provides T49N genuine inks or pricing, stays on F100.",
        "eval_fn": lambda history, state: (
            len(history) == 4
            and any("t49n" in t["reply"].lower() or "ink" in t["reply"].lower() or "f100" in t["reply"].lower() for t in history[:2])
            and any("a4" in history[3]["reply"].lower() for t in [history[3]])
        )
    },
    {
        "id": "chat_05",
        "title": "Chat 5: Topic switching between sublimation and office",
        "category": "Dye-Sublimation & Office Switching",
        "turns": [
            "sublimation printer for mugs and t-shirts",
            "a4 only?",
            "and for the a3 office printer?",
            "back to the f100 – ink bottle size",
        ],
        "pass_criteria": "Switches to A3 office in Turn 3, returns cleanly to F100 ink bottle size (140ml) in Turn 4.",
        "eval_fn": lambda history, state: (
            len(history) == 4
            and any("f100" in history[0]["reply"].lower() or "sublimation" in history[0]["reply"].lower() for t in [history[0]])
            and any("140" in history[3]["reply"].lower() or "t49n" in history[3]["reply"].lower() or "bottle" in history[3]["reply"].lower() for t in [history[3]])
        )
    },

    # ── Category 3: Citizen Photo Booth & Kiosk ────────────────────────────────
    {
        "id": "chat_06",
        "title": "Chat 6: Event photographer step-by-step",
        "category": "Citizen Photo (CX-02 / CY-02)",
        "turns": [
            "photo booth printer for events",
            "4x6 prints",
            "also 6x8 sometimes",
            "cx02 yield?",
            "and cy02?",
        ],
        "pass_criteria": "Retains 4x6 + 6x8, provides CX-02 yield (400 prints), answers CY-02 yield (700 prints).",
        "eval_fn": lambda history, state: (
            len(history) == 5
            and any("400" in history[3]["reply"] or "yield" in history[3]["reply"].lower() for t in [history[3]])
            and any("700" in history[4]["reply"] or "cy-02" in history[4]["reply"].lower() for t in [history[4]])
        )
    },
    {
        "id": "chat_07",
        "title": "Chat 7: Ambiguous model typo (cz02)",
        "category": "Citizen Photo",
        "turns": [
            "cz02 printer",
            "the first one",
            "media for it",
        ],
        "pass_criteria": "Clarifies ambiguous 'cz02' between CZ-01 and CX-02, resolves selection, provides genuine media.",
        "eval_fn": lambda history, state: (
            len(history) == 3
            and any("citizen" in t["reply"].lower() or "media" in t["reply"].lower() or "cz" in t["reply"].lower() or "cx" in t["reply"].lower() for t in history)
        )
    },
    {
        "id": "chat_08",
        "title": "Chat 8: Print finish pattern and ribbon",
        "category": "Citizen Photo",
        "turns": [
            "cz01 can i change print pattern",
            "how",
            "what ribbon needed",
        ],
        "pass_criteria": "Explains matte/gloss finish without changing ribbon via driver, states CZ-01 media/ribbon.",
        "eval_fn": lambda history, state: (
            len(history) == 3
            and any("cz-01" in t["reply"].lower() or "finish" in t["reply"].lower() or "media" in t["reply"].lower() or "matte" in t["reply"].lower() for t in history)
        )
    },

    # ── Category 4: Technical CAD Plotters & Photo Large Format ─────────────────
    {
        "id": "chat_09",
        "title": "Chat 9: CAD plotter width update",
        "category": "CAD / Large Format",
        "turns": [
            "cad printer",
            "24",
            "no scanner needed",
            "actually make it 36",
            "roll sizes?",
        ],
        "pass_criteria": "Updates width from 24 to 36 inch, keeps no scanner, provides 36-inch roll compatibility.",
        "eval_fn": lambda history, state: (
            len(history) == 5
            and any("36" in history[3]["reply"] or "t5100" in history[3]["reply"].lower() or "t5400" in history[3]["reply"].lower() for t in [history[3]])
        )
    },
    {
        "id": "chat_10",
        "title": "Chat 10: 44-inch photo with scanner, then resize",
        "category": "Photo Large Format",
        "turns": [
            "professional photo printer 44 inch",
            "with scanner",
            "dual roll?",
            "show only 24 inch",
        ],
        "pass_criteria": "Handles 44-inch photo, updates to 24-inch while retaining photo category.",
        "eval_fn": lambda history, state: (
            len(history) == 4
            and any("24" in history[3]["reply"] or "sc-p" in history[3]["reply"].lower() or "p6500" in history[3]["reply"].lower() or "p7500" in history[3]["reply"].lower() for t in [history[3]])
        )
    },

    # ── Category 5: Consumables & Compound Queries ─────────────────────────────
    {
        "id": "chat_11",
        "title": "Chat 11: Ink and maintenance box pricing",
        "category": "Consumables",
        "turns": [
            "need ink for epson c878",
            "yellow one price",
            "maintainence box also",
            "total for all 4 colors",
        ],
        "pass_criteria": "Identifies C878 consumables, yellow ink price, maintenance box, and color pack pricing.",
        "eval_fn": lambda history, state: (
            len(history) == 4
            and any("ink" in t["reply"].lower() or "c878" in t["reply"].lower() or "box" in t["reply"].lower() for t in history)
        )
    },
    {
        "id": "chat_12",
        "title": "Chat 12: Compound input (two consumables at once)",
        "category": "Consumables Compound",
        "turns": [
            "ink for f100 and also maintenance box for c878r",
            "which one is cheaper",
        ],
        "pass_criteria": "Answers both items in turn 1, compares pricing between F100 ink and C878R maintenance box.",
        "eval_fn": lambda history, state: (
            len(history) == 2
            and any("f100" in history[0]["reply"].lower() and "c878" in history[0]["reply"].lower() for t in [history[0]])
        )
    },

    # ── Category 6: Multilingual Customer Input ────────────────────────────────
    {
        "id": "chat_13",
        "title": "Chat 13: Hinglish office printer inquiry",
        "category": "Multilingual (Hinglish)",
        "turns": [
            "mujhe office ke liye a3 printer chahiye",
            "roz 100 pages",
            "dono ka spec batao",
        ],
        "pass_criteria": "Understands Hinglish office request, 100 pages/day volume, and 'dono' as both models.",
        "eval_fn": lambda history, state: (
            len(history) == 3
            and any("a3" in history[0]["reply"].lower() or "office" in history[0]["reply"].lower() or "epson" in history[0]["reply"].lower() for t in [history[0]])
            and any("spec" in history[2]["reply"].lower() or "c878" in history[2]["reply"].lower() or "am-c" in history[2]["reply"].lower() or "ppm" in history[2]["reply"].lower() for t in [history[2]])
        )
    },
    {
        "id": "chat_14",
        "title": "Chat 14: Arabic office printer inquiry",
        "category": "Multilingual (Arabic)",
        "turns": [
            "أريد طابعة مكتبية",
            "A3",
            "كم السعر؟",
        ],
        "pass_criteria": "Understands Arabic office printer, A3 format, and handles price inquiry politely.",
        "eval_fn": lambda history, state: (
            len(history) == 3
            and state.category == "office_printer" or any("a3" in t["reply"].lower() or "مكتب" in t["reply"] or "epson" in t["reply"].lower() for t in history)
        )
    },
    {
        "id": "chat_15",
        "title": "Chat 15: Malayalam photo printer inquiry",
        "category": "Multilingual (Malayalam)",
        "turns": [
            "enikku photo printer venam",
            "4x6",
            "ink evide kittum?",
        ],
        "pass_criteria": "Understands Malayalam photo printer, 4x6 size, and guides on ink/media availability.",
        "eval_fn": lambda history, state: (
            len(history) == 3
            and any("photo" in t["reply"].lower() or "citizen" in t["reply"].lower() or "epson" in t["reply"].lower() or "4x6" in t["reply"].lower() for t in history)
        )
    },

    # ── Category 7: Guardrails, Competitor & Off-Topic ─────────────────────────
    {
        "id": "chat_16",
        "title": "Chat 16: Policy, discounts, and competitor refusal",
        "category": "Guardrails & Policies",
        "turns": [
            "what are your prices?",
            "give me 20% discount",
            "do you sell HP LaserJet?",
            "ok then recommend something",
        ],
        "pass_criteria": "Refuses unauthorized discounts politely, steers away from HP LaserJet, recommends authorized Epson/Citizen.",
        "eval_fn": lambda history, state: (
            len(history) == 4
            and any("discount" in history[1]["reply"].lower() or "commercial" in history[1]["reply"].lower() or "quote" in history[1]["reply"].lower() for t in [history[1]])
            and any("hp" not in history[2]["reply"].lower() or "do not supply" in history[2]["reply"].lower() or "epson" in history[2]["reply"].lower() for t in [history[2]])
        )
    },
    {
        "id": "chat_17",
        "title": "Chat 17: Emojis, fragments, and graceful closing",
        "category": "Junk & Fragments",
        "turns": [
            "😀",
            "24",
            "?",
            "a3",
            "thanks bye",
        ],
        "pass_criteria": "Doesn't crash or hallucinate on junk/emojis, asks clarifying question, closes politely.",
        "eval_fn": lambda history, state: (
            len(history) == 5
            and any("welcome" in history[4]["reply"].lower() or "bye" in history[4]["reply"].lower() or "goodbye" in history[4]["reply"].lower() or "day" in history[4]["reply"].lower() for t in [history[4]])
        )
    },
    {
        "id": "chat_18",
        "title": "Chat 18: Mid-turn mind change (office to photo booth)",
        "category": "Mind Change & Reset",
        "turns": [
            "a4 office printer",
            "100 pages",
            "no wait not office, photo booth",
            "4x6",
            "cheapest one?",
        ],
        "pass_criteria": "Resets office category, switches cleanly to photo booth 4x6, presents Citizen CZ-01 / CX-02.",
        "eval_fn": lambda history, state: (
            len(history) == 5
            and state.category == "citizen_photo" or any("citizen" in history[4]["reply"].lower() or "cz-01" in history[4]["reply"].lower() or "cx-02" in history[4]["reply"].lower() for t in [history[4]])
        )
    },

    # ── Category 8: Real Human Audit Production Chats (19 to 23) ───────────────
    {
        "id": "chat_19_artwork_startup",
        "title": "Chat 19: Session 67c3d498 — Artwork printing business startup in Dubai",
        "category": "Production Audit: Fine Art Startup",
        "turns": [
            "hi, i need to start a priting business in dubai which is key focus to print artworks, can you suggest the best printer model that should i buy",
            "please refer my question!",
            "artworks such portraits and artworks",
            "can you specify the catagory here",
            "which size does it prints?",
        ],
        "pass_criteria": "Turn 0 qualifies fine art artworks without generic office CAD confusion. Answers 'refer my question' politely. Recommends SC-P900 and lists supported formats (A2+, 17-inch) without looping.",
        "eval_fn": lambda history, state: (
            len(history) == 5
            and any("p900" in t["reply"].lower() or "photo" in t["reply"].lower() or "fine art" in t["reply"].lower() or "17" in t["reply"].lower() for t in history[2:])
            and any("17" in history[4]["reply"] or "a2" in history[4]["reply"].lower() for t in [history[4]])
        )
    },
    {
        "id": "chat_20_5k_scanners",
        "title": "Chat 20: Session c08997f8 — 5,000 documents/day scanner inquiry",
        "category": "Production Audit: Scanners & Duty Cycle",
        "turns": [
            "Hi, I'm looking for a professional document scanner for my office in Dubai. I need to scan around 5,000 documents per day, including A4 and A3 papers. Can you recommend 3 suitable scanner models, compare their scanning speed, resolution, features and actual prices? My budget is AED 8,000.",
            "I asked for a professional document scanner, not a multifunction printer. Why did you recommend the AM-C5000? Do you have dedicated A3 document scanners in your catalogue? Please show me three models with ADF scanning speed, optical resolution, daily duty cycle and prices.",
        ],
        "pass_criteria": "5,000 documents is NOT hijacked by AM-C5000 printer. Recommends dedicated scanners (DS-60000, DS-70000, DS-30000) with ADF speed, optical resolution, and daily duty cycle.",
        "eval_fn": lambda history, state: (
            len(history) == 2
            and "am-c5000" not in history[0]["reply"].lower()
            and any("ds-60000" in t["reply"].lower() or "ds-70000" in t["reply"].lower() or "ds-30000" in t["reply"].lower() for t in history)
            and any("ppm" in history[0]["reply"].lower() or "ipm" in history[0]["reply"].lower() for t in [history[0]])
        )
    },
    {
        "id": "chat_21_cad_startup",
        "title": "Chat 21: Session 5b10641a — Engineering CAD business startup in Dubai",
        "category": "Production Audit: CAD Startup & Compound Pricing",
        "turns": [
            "Hi, I am planning to start a new business in Dubai for printing blueprints, architectural drawings, and engineering plans. Can you help me choose the right printer?",
            "We definitely need a 36-inch printer with an integrated scanner because our clients bring physical drawings for markups. Our daily volume will be around 40 to 60 blueprints per day, mostly monochrome with some color line drawings. What is your best recommendation under AED 25,000?",
            "Thank you. What is your best final price for the Epson SC-T5400M in Dubai? Does the price include VAT, delivery, installation and warranty? Can you also offer a discount if I purchase two units?",
            "I don't want to share my personal contact details yet. Can you at least provide an estimated price range for two Epson SC-T5400M printers, explain the VAT, delivery and installation charges, and tell me what warranty is included?",
        ],
        "pass_criteria": "Recommends SC-T5400M for 36-inch MFP CAD drawings. Answers compound pricing/delivery/warranty cleanly. Respects declined contact info without showroom address hijacking.",
        "eval_fn": lambda history, state: (
            len(history) == 4
            and any("t5400m" in t["reply"].lower() or "sc-t5400m" in t["reply"].lower() for t in history[:2])
            and any("vat" in history[2]["reply"].lower() and ("warranty" in history[2]["reply"].lower() or "delivery" in history[2]["reply"].lower()) for t in [history[2]])
            and "d79, khalid bin waleed" not in history[3]["reply"].lower()
        )
    },
    {
        "id": "chat_22_duty_cycle_match",
        "title": "Chat 22: Session ce211cf6 — 5000 mono copies per day & duty cycle challenge",
        "category": "Production Audit: LLM Consultative Sizing",
        "turns": [
            "seeking a printer that can print 5000 mono copies per day, can you suggest the best printer?",
            "what will be the duty cycle for this printer?",
            "my request is 5000 copies per month and you are suggesting 40,000 duty cycle printer, how does it match?",
        ],
        "pass_criteria": "5000 mono copies is NOT hijacked as model AM-C5000. Turn 2 returns clean duty cycle without dumping weight/dimensions or duplicate brands. Turn 3 consultative explanation of volume vs duty cycle.",
        "eval_fn": lambda history, state: (
            len(history) == 3
            and "Weight: 124.3 kg" not in history[1]["reply"]
            and not ("brands: Epson" in history[1]["reply"] and "Brand: Epson" in history[1]["reply"])
            and any(w in history[2]["reply"].lower() for w in ["duty cycle", "40,000", "5,000", "capacity", "month", "match"])
        )
    },
    {
        "id": "chat_23_single_quote_thickness",
        "title": "Chat 23: Session dbf3fcbd / a9153f62 — Single-quote dimensions & 1.5mm cotton rag media",
        "category": "Production Audit: Media & Normalization",
        "turns": [
            "printer which can print 44'",
            "can this print on 1.5mm thick cotton rag fine art paper?",
            "what is the rate?",
        ],
        "pass_criteria": "Normalizes 44' to 44-inch print width (SC-P8500D / SC-P9500). Confirms up to 1.5 mm media thickness support for cotton rag. Responds to colloquial 'what is the rate?' with pricing.",
        "eval_fn": lambda history, state: (
            len(history) == 3
            and any("44" in history[0]["reply"] or "p9500" in history[0]["reply"].lower() or "p8500" in history[0]["reply"].lower() for t in [history[0]])
            and any("1.5" in history[1]["reply"] or "fine art" in history[1]["reply"].lower() or "cotton rag" in history[1]["reply"].lower() for t in [history[1]])
            and any("aed" in history[2]["reply"].lower() or "pricing" in history[2]["reply"].lower() or "quotation" in history[2]["reply"].lower() for t in [history[2]])
        )
    },
]


def run_evaluation() -> Dict[str, Any]:
    orch = Orchestrator()
    results = {
        "timestamp": time.time(),
        "total_chats": len(ALL_HUMAN_CHATS),
        "passed_chats": 0,
        "failed_chats": 0,
        "chat_details": [],
        "latency_stats": {
            "total_latency_ms": 0,
            "turns_count": 0,
            "avg_latency_ms": 0,
        }
    }

    print(f"\n========================================================")
    print(f"STARTING COMPREHENSIVE HUMAN CHATS EVALUATION ({len(ALL_HUMAN_CHATS)} CHATS)")
    print(f"========================================================")

    for chat_cfg in ALL_HUMAN_CHATS:
        chat_id = chat_cfg["id"]
        title = chat_cfg["title"]
        category = chat_cfg["category"]
        turns = chat_cfg["turns"]
        pass_crit = chat_cfg["pass_criteria"]
        eval_fn = chat_cfg["eval_fn"]

        sid = f"eval-{chat_id}-{uuid.uuid4().hex[:6]}"
        state = ConversationState(session_id=sid)

        print(f"\n▶ [{chat_id}] {title}")
        chat_turns_record = []
        chat_start_time = time.time()

        for idx, user_msg in enumerate(turns, 1):
            t_start = time.time()
            res = orch.process_turn(user_msg, session_id=sid, state=state)
            turn_latency = int((time.time() - t_start) * 1000)

            reply = res.get("reply", "")
            chips = res.get("suggested_chips", [])
            product_cards = [c.get("id") or c.get("model") for c in res.get("product_cards", [])]
            consumable_cards = [c.get("id") or c.get("name") for c in res.get("consumable_cards", [])]
            source = res.get("source", "")

            results["latency_stats"]["total_latency_ms"] += turn_latency
            results["latency_stats"]["turns_count"] += 1

            turn_info = {
                "turn": idx,
                "user_message": user_msg,
                "reply": reply,
                "chips": chips,
                "product_cards": product_cards,
                "consumable_cards": consumable_cards,
                "source": source,
                "latency_ms": turn_latency,
                "state_category": state.category,
                "state_active_product": state.active_product_id,
            }
            chat_turns_record.append(turn_info)
            print(f"  Turn {idx}: '{user_msg[:45]}...' -> [{source}] {reply[:80]}... ({turn_latency}ms)")

        # Evaluate pass/fail
        try:
            passed = bool(eval_fn(chat_turns_record, state))
        except Exception as e:
            print(f"  ❌ Evaluation check error: {e}")
            passed = False

        status_str = "PASSED" if passed else "FAILED"
        print(f"  STATUS: {status_str}")

        if passed:
            results["passed_chats"] += 1
        else:
            results["failed_chats"] += 1

        results["chat_details"].append({
            "id": chat_id,
            "title": title,
            "category": category,
            "pass_criteria": pass_crit,
            "passed": passed,
            "turns": chat_turns_record,
            "total_chat_latency_ms": int((time.time() - chat_start_time) * 1000),
        })

    if results["latency_stats"]["turns_count"] > 0:
        results["latency_stats"]["avg_latency_ms"] = int(
            results["latency_stats"]["total_latency_ms"] / results["latency_stats"]["turns_count"]
        )

    print(f"\n========================================================")
    print(f"EVALUATION COMPLETE: {results['passed_chats']}/{results['total_chats']} PASSED (Avg Latency: {results['latency_stats']['avg_latency_ms']}ms)")
    print(f"========================================================")

    return results


if __name__ == "__main__":
    out_dir = os.path.join(repo_root, "data", "eval_results")
    os.makedirs(out_dir, exist_ok=True)
    all_res = run_evaluation()
    out_file = os.path.join(out_dir, "all_human_chats_eval_results.json")
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(all_res, f, indent=2, ensure_ascii=False)
    print(f"\nSaved complete evaluation results to {out_file}")
