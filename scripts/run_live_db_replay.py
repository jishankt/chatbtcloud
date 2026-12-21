#!/usr/bin/env python3
"""
Live HTTP continuous-chat replay runner for grouped_db_chats.json.
Replays each chat session separately through POST /api/chat in turn order,
recording latency, source, LLM usage, card counts, errors/fallbacks, and replies.
"""

import argparse
import json
from pathlib import Path
import time
import urllib.request

INPUT_PATH = Path("/opt/salesai/data/extracted_conversations/grouped_db_chats.json")
OUTPUT_PATH = Path("/opt/salesai/data/extracted_conversations/live_db_replay_results.json")


def post_chat(base_url: str, session_id: str, message: str, timeout: float = 45.0) -> dict:
    for attempt in range(4):
        req = urllib.request.Request(
            f"{base_url.rstrip('/')}/api/chat",
            data=json.dumps({"message": message, "session_id": session_id}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 3:
                wait_s = int(e.headers.get("Retry-After", "5") or 5)
                time.sleep(min(wait_s, 15))
                continue
            raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5050")
    parser.add_argument("--max-per-group", type=int, default=0, help="0 = all sessions")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    data = json.loads(INPUT_PATH.read_text(encoding="utf-8"))
    groups = data.get("groups", {})

    results = []
    done_sids = set()
    if args.resume and OUTPUT_PATH.exists():
        saved = json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        results = saved.get("sessions", [])
        done_sids = {s["orig_session_id"] for s in results}

    selected = []
    for gname, sessions in groups.items():
        subset = sessions[: args.max_per_group] if args.max_per_group > 0 else sessions
        for s in subset:
            sid_key = s.get("source_session_id") or s.get("session_id")
            if sid_key not in done_sids:
                selected.append((gname, s))

    print(f"Replaying {len(selected)} sessions against {args.base_url}/api/chat ...", flush=True)
    t_all = time.perf_counter()

    for idx, (gname, sess) in enumerate(selected, 1):
        orig_sid = sess.get("source_session_id") or sess.get("session_id") or f"s{idx}"
        replay_sid = f"dbreplay-{orig_sid}-{int(time.time())}"
        turns_out = []
        sess_ok = True

        for t_idx, turn in enumerate(sess.get("turns", []), 1):
            msg = (turn if isinstance(turn, str) else (turn.get("user_message") or turn.get("message") or "")).strip()
            if not msg:
                continue
            t0 = time.perf_counter()
            try:
                res = post_chat(args.base_url, replay_sid, msg)
                ms = round((time.perf_counter() - t0) * 1000, 1)
                src = res.get("source", "")
                reply = (res.get("reply") or "").strip()
                is_err = (
                    not reply
                    or src.startswith("fallback:")
                    or "unexpected issue" in reply.lower()
                )
                if is_err:
                    sess_ok = False
                turns_out.append({
                    "turn": t_idx,
                    "user": msg,
                    "source": src,
                    "is_llm": bool(res.get("is_llm_generated")),
                    "latency_ms": ms,
                    "product_cards": len(res.get("product_cards") or []),
                    "consumable_cards": len(res.get("consumable_cards") or []),
                    "ok": not is_err,
                    "reply": reply,
                })
            except Exception as exc:
                ms = round((time.perf_counter() - t0) * 1000, 1)
                sess_ok = False
                turns_out.append({
                    "turn": t_idx,
                    "user": msg,
                    "source": "http_error",
                    "is_llm": False,
                    "latency_ms": ms,
                    "product_cards": 0,
                    "consumable_cards": 0,
                    "ok": False,
                    "reply": f"ERROR: {exc}",
                })

        results.append({
            "group": gname,
            "orig_session_id": orig_sid,
            "replay_session_id": replay_sid,
            "turn_count": len(turns_out),
            "ok": sess_ok,
            "turns": turns_out,
        })

        total_turns = sum(len(s["turns"]) for s in results)
        ok_turns = sum(1 for s in results for t in s["turns"] if t["ok"])
        payload = {
            "base_url": args.base_url,
            "sessions_tested": len(results),
            "total_turns": total_turns,
            "ok_turns": ok_turns,
            "failed_turns": total_turns - ok_turns,
            "elapsed_s": round(time.perf_counter() - t_all, 1),
            "sessions": results,
        }
        OUTPUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[{idx}/{len(selected)}] {gname} | {orig_sid[:8]} | turns={len(turns_out)} | ok={sess_ok}", flush=True)


if __name__ == "__main__":
    main()
