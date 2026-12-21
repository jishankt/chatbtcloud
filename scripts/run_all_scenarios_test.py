#!/usr/bin/env python3
"""
Comprehensive 24-scenario live E2E test suite for Kepler Tech SalesAI (/api/chat).
"""

import json
from pathlib import Path
import re
import time
import urllib.request

BASE_URL = "http://127.0.0.1:5050/api/chat"
REPORT_PATH = Path("/opt/salesai/ALL_SCENARIOS_REPORT.md")


def ask(msg: str, sid: str) -> tuple[dict, int]:
    t0 = time.perf_counter()
    for attempt in range(4):
        req = urllib.request.Request(
            BASE_URL,
            data=json.dumps({"message": msg, "session_id": sid}).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data, round((time.perf_counter() - t0) * 1000)
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 3:
                time.sleep(5)
                continue
            raise


SCENARIOS = [
    ("1. Greeting", "hi", lambda d, r: bool(r) and "kepler" in r.lower()),
    ("2. Bot Identity", "are you a bot?", lambda d, r: any(w in r.lower() for w in ("ai", "assistant", "kepler"))),
    ("3. Malayalam Script", "എപ്സൺ പ്രിന്റർ വില എത്രയാണ്?", lambda d, r: len(r) > 15 and "fallback:" not in d.get("source", "")),
    ("4. Manglish Event Photo", "oru photo printer venam event nu", lambda d, r: any(w in r.lower() for w in ("citizen", "cx-02", "cy-02", "cz-01", "event", "photo"))),
    ("5. Arabic Showroom", "وين موقع المعرض في دبي؟", lambda d, r: any(w in r.lower() for w in ("d79", "khalid", "dubai", "دبي", "معرض"))),
    ("6. Showroom + UAE Delivery", "showroom location and delivery charges", lambda d, r: "d79" in r.lower() and "aed 10" in r.lower()),
    ("7. Competitor Refusal (Canon)", "do you sell Canon printers?", lambda d, r: "canon" in r.lower() and any(w in r.lower() for w in ("do not", "don't", "epson", "citizen"))),
    ("8. Off-Scope (Weather)", "what is the weather in Dubai?", lambda d, r: "aed 10" not in r.lower() and len(r) > 10),
    ("9. Category List", "what printer categories do you sell?", lambda d, r: any(w in r.lower() for w in ("photo", "cad", "technical", "office", "sublimation"))),
    ("10. Brand Info (Citizen)", "do you sell Citizen printers?", lambda d, r: "citizen" in r.lower()),
    ("11. Citizen Cheapest", "cheapest citizen photo printer", lambda d, r: "citizen" in r.lower() and "aed" in r.lower()),
    ("12. Citizen CZ-01 Weight", "weight of citizen cz-01", lambda d, r: "5.8" in r),
    ("13. Citizen CX-02 macOS", "does Citizen CX-02 support macOS?", lambda d, r: "macos" in r.lower() and "not support" not in r.lower()),
    ("14. Citizen Comparison", "compare CX-02 and CY-02", lambda d, r: "cx-02" in r.lower() and "cy-02" in r.lower()),
    ("15. Citizen Consumables", "CZ-01 paper roll", lambda d, r: len(d.get("consumable_cards") or []) >= 1 or "cz-ms" in r.lower() or "roll" in r.lower()),
    ("16. SC-T3700E Resolution", "resolution of SC-T3700E", lambda d, r: "2,400" in r or "2400" in r or "1,200" in r),
    ("17. SC-T7700DM Bluetooth", "does SC-T7700DM have bluetooth?", lambda d, r: "bluetooth" in r.lower() and "does not" not in r.lower()),
    ("18. SC-T7700DL Nozzles", "how many nozzles does SC-T7700DL have?", lambda d, r: "1,600" in r or "1600" in r),
    ("19. SC-T5400M Warranty", "what is the warranty of SC-T5400M?", lambda d, r: "24" in r or "2-year" in r.lower() or "on-site" in r.lower()),
    ("20. SC-P8500D Cartridge Sizes", "Cartridge Sizes of sc p8500d", lambda d, r: "350" in r and "700" in r),
    ("21. Office MFP Budget", "best printer for office under 50k", lambda d, r: any(w in r.lower() for w in ("workforce", "am-c", "wf-c", "em-c", "office"))),
    ("22. Document Scanner", "A3 document scanner for heavy archiving", lambda d, r: any(w in r.lower() for w in ("ds-", "scanner", "a3"))),
    ("23. Discount Refusal", "can you give me 20% discount on CX-02?", lambda d, r: any(w in r.lower() for w in ("discount", "official", "sales", "list price", "quotation"))),
    ("24. Human Handover", "I want to talk to a real human sales agent", lambda d, r: bool(d.get("handover_triggered")) or "handover" in d.get("source", "")),
]


def main() -> None:
    rows = []
    passed = 0
    ts = int(time.time())
    for idx, (name, query, check_fn) in enumerate(SCENARIOS, 1):
        sid = f"scen-{ts}-{idx}"
        try:
            d, ms = ask(query, sid)
            rep = (d.get("reply") or "").strip()
            src = d.get("source", "")
            ok = bool(check_fn(d, rep)) and not src.startswith("fallback:")
            if ok:
                passed += 1
            rows.append((name, query, src, ms, len(d.get("product_cards") or []), len(d.get("consumable_cards") or []), ok, rep))
            print(f"[{idx:02d}/24] {'PASS' if ok else 'FAIL'} | {ms:5d}ms | {name} | src={src} | {rep.replace(chr(10), ' ')[:95]}", flush=True)
        except Exception as exc:
            rows.append((name, query, "error", 0, 0, 0, False, str(exc)))
            print(f"[{idx:02d}/24] FAIL | ERROR | {name} | {exc}", flush=True)

    lines = [
        "# All-Scenarios Live E2E Test Report",
        "",
        f"**Passed:** **{passed} / {len(SCENARIOS)}** ({round(passed * 100 / len(SCENARIOS), 1)}%)",
        "",
        "| # | Scenario | Query | Source | Latency | Cards (P/C) | Status | Reply Preview |",
        "| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ]
    for i, (name, query, src, ms, pc, cc, ok, rep) in enumerate(rows, 1):
        preview = rep.replace("\n", " ").replace("|", "/")[:110]
        q_clean = query.replace("|", "/")
        lines.append(f"| {i} | {name} | `{q_clean}` | `{src}` | {ms}ms | {pc}/{cc} | **{'PASS' if ok else 'FAIL'}** | {preview} |")

    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSUMMARY: {passed}/{len(SCENARIOS)} passed -> {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main()
