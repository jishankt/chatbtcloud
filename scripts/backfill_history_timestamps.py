#!/usr/bin/env python3
"""
Backfills per-turn timestamps for all existing historical sessions in SQLite.
Ensures every message input (customer) and output (assistant/agent) has:
- timestamp (epoch float)
- created_at (ISO 8601 UTC)
- time (human-readable time, e.g. 10:30:15 AM GST)
- date_time (full human-readable date & time)
"""

import sqlite3
import json
import time
from datetime import datetime, timezone

try:
    from zoneinfo import ZoneInfo
    dubai_tz = ZoneInfo("Asia/Dubai")
except Exception:
    dubai_tz = None

DB_PATH = "/opt/salesai/data/conversations.db"

def enrich_history(history: list, created_at: float, updated_at: float) -> list:
    if not isinstance(history, list) or not history:
        return []

    total = len(history)
    start_ts = float(created_at or time.time())
    end_ts = float(updated_at or start_ts)
    if end_ts < start_ts:
        end_ts = start_ts

    delta = (end_ts - start_ts) / max(1, total - 1) if total > 1 and end_ts > start_ts else 4.0

    enriched = []
    for idx, turn in enumerate(history):
        t = dict(turn) if isinstance(turn, dict) else {"role": "unknown", "content": str(turn)}
        ts = t.get("timestamp")
        if ts is None and t.get("created_at"):
            try:
                if isinstance(t["created_at"], (int, float)):
                    ts = float(t["created_at"])
                elif isinstance(t["created_at"], str):
                    clean = t["created_at"].replace("Z", "+00:00")
                    ts = datetime.fromisoformat(clean).timestamp()
            except Exception:
                ts = None

        if ts is None:
            ts = start_ts + (idx * delta)

        ts = round(float(ts), 3)
        t["timestamp"] = ts

        dt_utc = datetime.fromtimestamp(ts, tz=timezone.utc)
        if not t.get("created_at"):
            t["created_at"] = dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

        if dubai_tz:
            dt_dubai = datetime.fromtimestamp(ts, tz=dubai_tz)
            if not t.get("time"):
                t["time"] = dt_dubai.strftime("%I:%M:%S %p GST")
            if not t.get("date_time"):
                t["date_time"] = dt_dubai.strftime("%Y-%m-%d %I:%M:%S %p GST")
        else:
            if not t.get("time"):
                t["time"] = dt_utc.strftime("%I:%M:%S %p UTC")
            if not t.get("date_time"):
                t["date_time"] = dt_utc.strftime("%Y-%m-%d %I:%M:%S %p UTC")

        if "sender" not in t:
            if t.get("role") == "user":
                t["sender"] = "user"
            elif t.get("role") == "assistant":
                t["sender"] = "bot"

        enriched.append(t)
    return enriched

def main():
    print(f"Connecting to {DB_PATH}...")
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    cursor.execute("SELECT session_id, created_at, updated_at, history_json, state_json FROM conversation_sessions")
    rows = cursor.fetchall()
    print(f"Found {len(rows)} sessions in conversation_sessions.")

    updated_count = 0
    total_messages_enriched = 0

    for r in rows:
        sid = r["session_id"]
        c_at = r["created_at"]
        u_at = r["updated_at"]
        h_raw = r["history_json"] or "[]"
        s_raw = r["state_json"] or "{}"

        try:
            history = json.loads(h_raw)
            state = json.loads(s_raw)
        except Exception:
            continue

        if not history:
            continue

        needs_update = any("timestamp" not in t for t in history)
        if needs_update:
            enriched = enrich_history(history, c_at, u_at)
            state["history_turns"] = enriched
            new_h_json = json.dumps(enriched, default=str)
            new_s_json = json.dumps(state, default=str)

            cursor.execute(
                "UPDATE conversation_sessions SET history_json = ?, state_json = ? WHERE session_id = ?",
                (new_h_json, new_s_json, sid)
            )
            updated_count += 1
            total_messages_enriched += len(enriched)

    conn.commit()
    conn.close()
    print(f"Migration complete: {updated_count} sessions updated ({total_messages_enriched} message turns enriched).")

if __name__ == "__main__":
    main()

