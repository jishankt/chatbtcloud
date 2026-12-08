#!/usr/bin/env python3
"""
Comprehensive Automated Evaluation Script for Historical Database Questions.
Reads real customer questions extracted from conversations.db (CUSTOMER_QUESTIONS_DATABASE.json),
executes them concurrently against the SalesAI Orchestrator without altering application code,
and produces a structured statistical report across all 12 categories.
"""

import sys
import os
import json
import time
import re
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, "/opt/salesai")

from agent.orchestrator import Orchestrator
from domain.conversation_state import ConversationState


def load_db_questions(filepath: str, sample_per_category: int = 30):
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Group unique questions by category
    cat_to_questions = defaultdict(list)
    seen_by_cat = defaultdict(set)

    for item in data:
        cat = item.get("category", "General Inquiries & Requirements")
        q = (item.get("question") or "").strip()
        if not q:
            continue
        if q not in seen_by_cat[cat]:
            seen_by_cat[cat].add(q)
            cat_to_questions[cat].append({
                "id": item.get("id"),
                "session_id": item.get("session_id"),
                "category": cat,
                "question": q,
            })

    # Sample from each category
    sampled_questions = []
    for cat, q_list in sorted(cat_to_questions.items()):
        if sample_per_category > 0 and len(q_list) > sample_per_category:
            subset = q_list[:sample_per_category]
        else:
            subset = q_list
        sampled_questions.extend(subset)

    return sampled_questions, cat_to_questions


def evaluate_single_question(item: dict, orch: Orchestrator) -> dict:
    q = item["question"]
    cat = item["category"]
    qid = item.get("id")
    sess_id = item.get("session_id", "sess")

    state = ConversationState(session_id=f"eval_db_{sess_id[:12]}_{qid}_{int(time.time()*1000)%100000}")
    t0 = time.time()

    try:
        res = orch.process_turn(q, state=state)
        elapsed_ms = (time.time() - t0) * 1000

        reply = res.get("reply", "").strip()
        source = res.get("source", "unknown")
        p_cards = res.get("product_cards", [])
        c_cards = res.get("consumable_cards", [])
        chips = res.get("suggested_chips", [])
        agent = res.get("active_agent", {}).get("name", "SalesAI Agent")

        # Failure criteria:
        # 1. Empty reply
        # 2. Crash or error string
        # 3. Generic unhandled fallback e.g. "I did not understand" or "How can I help you today?" without content
        is_empty = len(reply) == 0
        is_generic_fail = (
            "i did not understand" in reply.lower()
            or ("how can i help you today?" in reply.lower() and len(reply) < 80)
            or "an internal error occurred" in reply.lower()
        )
        is_passed = not is_empty and not is_generic_fail

        # Classify response characteristics
        has_cards = len(p_cards) > 0 or len(c_cards) > 0
        has_pricing = bool(re.search(r"\b(?:AED\s*[\d,.]+|Price on Request)\b", reply, re.I))
        has_links = "http" in reply or len(p_cards) > 0

        return {
            "id": qid,
            "category": cat,
            "question": q,
            "passed": is_passed,
            "status": "PASS" if is_passed else "FAIL",
            "latency_ms": round(elapsed_ms, 1),
            "source": source,
            "agent": agent,
            "reply_length": len(reply),
            "reply_preview": reply.replace("\n", " ")[:120],
            "product_cards_count": len(p_cards),
            "consumable_cards_count": len(c_cards),
            "suggested_chips_count": len(chips),
            "has_pricing": has_pricing,
            "has_links": has_links,
            "error": None if is_passed else ("Empty reply" if is_empty else "Generic fallback"),
        }

    except Exception as e:
        elapsed_ms = (time.time() - t0) * 1000
        return {
            "id": qid,
            "category": cat,
            "question": q,
            "passed": False,
            "status": "ERROR",
            "latency_ms": round(elapsed_ms, 1),
            "source": "exception:crash",
            "agent": "Crash",
            "reply_length": 0,
            "reply_preview": "",
            "product_cards_count": 0,
            "consumable_cards_count": 0,
            "suggested_chips_count": 0,
            "has_pricing": False,
            "has_links": False,
            "error": str(e),
        }


def run_evaluation(
    input_file: str = "/opt/salesai/docs/CUSTOMER_QUESTIONS_DATABASE.json",
    sample_per_category: int = 30,
    max_workers: int = 8,
    output_file: str = "/opt/salesai/data/extracted_conversations/all_db_questions_eval_results.json"
):
    print("=" * 80)
    print(" COMPREHENSIVE HISTORICAL DB QUESTIONS EVALUATION")
    print(f" Source Database File    : {input_file}")
    print(f" Sample Per Category     : {sample_per_category if sample_per_category > 0 else 'ALL UNIQUE'}")
    print(f" Worker Threads          : {max_workers}")
    print(f" Output Results File     : {output_file}")
    print("=" * 80)

    sampled_questions, cat_to_questions = load_db_questions(input_file, sample_per_category)
    total_q = len(sampled_questions)
    print(f"Total questions selected for evaluation: {total_q} across {len(cat_to_questions)} categories.\n")

    orch = Orchestrator()

    t_suite_start = time.time()
    results = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(evaluate_single_question, q_item, orch) for q_item in sampled_questions]
        for idx, fut in enumerate(futures, 1):
            res = fut.result()
            results.append(res)
            status_tag = f"[{res['status']}]"
            print(f"[{idx:03d}/{total_q:03d}] {status_tag:7s} | {res['latency_ms']:6.1f}ms | {res['source']:32s} | ({res['category'][:22]}) Q: \"{res['question'][:45]}\"")

    total_time = time.time() - t_suite_start

    # Metrics aggregation
    passed_count = sum(1 for r in results if r["passed"])
    failed_count = total_q - passed_count
    pass_rate = round(passed_count / max(total_q, 1) * 100, 2)

    latencies = [r["latency_ms"] for r in results]
    avg_latency = round(sum(latencies) / max(len(latencies), 1), 1)
    p50_latency = round(sorted(latencies)[len(latencies) // 2], 1)
    p90_latency = round(sorted(latencies)[int(len(latencies) * 0.9)], 1)
    p99_latency = round(sorted(latencies)[int(len(latencies) * 0.99)], 1)

    # Category Breakdown
    cat_stats = defaultdict(lambda: {"total": 0, "passed": 0, "failed": 0, "latencies": [], "routes": Counter()})
    for r in results:
        c = r["category"]
        cat_stats[c]["total"] += 1
        if r["passed"]:
            cat_stats[c]["passed"] += 1
        else:
            cat_stats[c]["failed"] += 1
        cat_stats[c]["latencies"].append(r["latency_ms"])
        cat_stats[c]["routes"][r["source"]] += 1

    # Route Breakdown
    route_counts = Counter(r["source"] for r in results)

    # Save structured results
    summary_data = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_questions_tested": total_q,
        "total_passed": passed_count,
        "total_failed": failed_count,
        "overall_pass_rate_pct": pass_rate,
        "total_execution_time_sec": round(total_time, 2),
        "latency_stats_ms": {
            "avg": avg_latency,
            "p50": p50_latency,
            "p90": p90_latency,
            "p99": p99_latency,
        },
        "category_breakdown": {
            cat: {
                "total": stats["total"],
                "passed": stats["passed"],
                "failed": stats["failed"],
                "pass_rate_pct": round(stats["passed"] / max(stats["total"], 1) * 100, 2),
                "avg_latency_ms": round(sum(stats["latencies"]) / max(len(stats["latencies"]), 1), 1),
                "top_routes": dict(stats["routes"].most_common(4)),
            }
            for cat, stats in sorted(cat_stats.items())
        },
        "route_distribution": dict(route_counts.most_common(15)),
        "detailed_results": results,
    }

    os.makedirs(os.path.dirname(output_file), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(summary_data, f, indent=2, ensure_ascii=False)

    print("\n" + "=" * 80)
    print(" EVALUATION COMPLETED SUCCESSFULLY")
    print("=" * 80)
    print(f" Total Questions Tested : {total_q}")
    print(f" Questions Passed       : {passed_count} ({pass_rate}%)")
    print(f" Questions Failed       : {failed_count}")
    print(f" Total Time Elapsed     : {total_time:.2f}s (Avg: {avg_latency}ms/q, P90: {p90_latency}ms)")
    print("\nCATEGORY PERFORMANCE SUMMARY:")
    for cat, stats in sorted(cat_stats.items()):
        pct = round(stats["passed"] / max(stats["total"], 1) * 100, 1)
        c_avg = round(sum(stats["latencies"]) / max(len(stats["latencies"]), 1), 1)
        print(f" • {cat:34s}: {stats['passed']:2d}/{stats['total']:2d} Passed ({pct:5.1f}%) | Avg: {c_avg:6.1f}ms")

    print(f"\nDetailed JSON report saved to: {output_file}")
    return summary_data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Evaluate historical DB customer questions.")
    parser.add_argument("--input", default="/opt/salesai/docs/CUSTOMER_QUESTIONS_DATABASE.json")
    parser.add_argument("--sample", type=int, default=30, help="Sample count per category (0 for all)")
    parser.add_argument("--workers", type=int, default=8, help="Number of worker threads")
    parser.add_argument("--output", default="/opt/salesai/data/extracted_conversations/all_db_questions_eval_results.json")
    args = parser.parse_args()

    run_evaluation(
        input_file=args.input,
        sample_per_category=args.sample,
        max_workers=args.workers,
        output_file=args.output,
    )

