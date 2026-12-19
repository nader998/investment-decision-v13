#!/usr/bin/env python3
"""Continue the already-paid 2026-12-16 depth-history pagination.
Only cursor requests are made; FundAI documents these as free for one hour.
Abort immediately if any continuation response reports a non-zero charge.
"""
import json, os, sys, time
from pathlib import Path
import requests

BASE = "https://fundai.ir/api/data/v1"
SLUG = "iar"
DATE = "2026-12-16"
INITIAL_CURSOR = "WyIyMDI2LTEyLTE2Iiw1MDAwXQ"
MAX_PAGES = 100  # hard safety ceiling; cursor pages are documented free for one hour
OUT = Path("backtest-output")
OUT.mkdir(exist_ok=True)

def charged(r):
    try:
        return int(float(r.headers.get("X-Credits-Charged", "0")))
    except (TypeError, ValueError):
        return -1

def main():
    key = os.environ.get("FUNDAI_API_KEY", "").strip()
    if not key:
        print("SKIPPED_NO_API_KEY")
        return 2
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {key}", "Accept": "application/json",
                      "User-Agent": "personal-gold-fund-depth-test/1.0"})
    cursor = INITIAL_CURSOR
    all_rows = []
    pages = []
    started = time.time()
    for page_no in range(1, MAX_PAGES + 1):
        r = s.get(f"{BASE}/companies/{SLUG}/depth/history/",
                  params={"cursor": cursor}, timeout=60)
        cost = charged(r)
        item = {"page": page_no, "http_status": r.status_code,
                "credits_charged": cost,
                "credits_remaining": r.headers.get("X-Credits-Remaining")}
        if cost != 0:
            item["status"] = "ABORTED_NONZERO_OR_UNKNOWN_CHARGE"
            pages.append(item)
            break
        r.raise_for_status()
        payload = r.json()
        rows = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(rows, list):
            raise ValueError("Unexpected response data shape")
        all_rows.extend(rows)
        next_cursor = payload.get("next_cursor") if isinstance(payload, dict) else None
        item.update({"rows": len(rows), "first_time": rows[0].get("time") if rows else None,
                     "last_time": rows[-1].get("time") if rows else None,
                     "has_next_cursor": bool(next_cursor)})
        pages.append(item)
        if not next_cursor:
            cursor = None
            break
        cursor = next_cursor
    complete = cursor is None
    times = [x.get("time") for x in all_rows if isinstance(x, dict)]
    levels = {}
    for x in all_rows:
        if isinstance(x, dict):
            k = str(x.get("level"))
            levels[k] = levels.get(k, 0) + 1
    summary = {
        "symbol": "عیار", "slug": SLUG, "date": DATE,
        "continuation_pages_fetched": len(pages),
        "continuation_rows": len(all_rows),
        "combined_with_first_page_rows": 5000 + len(all_rows),
        "all_pages_complete": complete,
        "remaining_cursor": cursor,
        "elapsed_seconds": round(time.time() - started, 2),
        "min_time": min(times) if times else None,
        "max_time": max(times) if times else None,
        "rows_by_level": levels,
        "pages": pages
    }
    (OUT / "fundai_depth_pagination_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "fundai_depth_pagination_rows.json").write_text(
        json.dumps(all_rows, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if complete else 1

if __name__ == "__main__":
    sys.exit(main())
