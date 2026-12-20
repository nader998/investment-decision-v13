#!/usr/bin/env python3
"""Probe Fundai historical order-book changes for one symbol/day."""
import csv, json, os, sys, time
from pathlib import Path
from urllib.parse import urlencode
import requests

BASE = "https://fundai.ir/api/data/v1"
SYMBOL = os.getenv("FUNDAI_SYMBOL") or "عیار"
DATE = os.getenv("FUNDAI_DATE") or "2026-12-16"
KEY = os.getenv("FUNDAI_API_KEY", "").strip()
OUT = Path("fundai_probe_output")
OUT.mkdir(exist_ok=True)

if not KEY:
    raise SystemExit("Missing FUNDAI_API_KEY secret. Add it in GitHub repo Actions secrets.")

s = requests.Session()
s.headers.update({"Authorization": f"Bearer {KEY}", "Accept": "application/json", "User-Agent": "fundai-depth-history-probe/1.0"})
# Resolve the official company slug first; the API documents /companies/?symbol=... as free.
lookup = s.get(f"{BASE}/companies/", params={"symbol": SYMBOL, "limit": 20}, timeout=30)
lookup.raise_for_status()
lookup_payload = lookup.json()
matches = lookup_payload.get("data") or []
def norm_symbol(value):
    value = str(value or "").replace("ك", "ک").replace("ي", "ی").replace("ى", "ی").replace("\u200c", "")
    return "".join(value.split())

match = next((x for x in matches if norm_symbol(x.get("symbol")) == norm_symbol(SYMBOL)), None)
if not match:
    (OUT / "company_lookup.json").write_text(json.dumps(lookup_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    raise SystemExit(f"Symbol {SYMBOL!r} not found in free /companies/ lookup; see company_lookup.json")
slug = match.get("slug")
if not slug:
    raise SystemExit("Company lookup returned no slug.")
url = f"{BASE}/companies/{slug}/depth/history/"
params = {"date": DATE, "limit": 5000}
all_rows, pages, headers_seen = [], 0, {}
while True:
    r = s.get(url, params=params, timeout=45)
    headers_seen = {k:v for k,v in r.headers.items() if k.lower().startswith("x-credits") or k.lower() in ("etag","x-request-id")}
    if r.status_code != 200:
        try: body = r.json()
        except Exception: body = r.text[:2000]
        (OUT / "error.json").write_text(json.dumps({"status":r.status_code,"body":body,"headers":headers_seen}, ensure_ascii=False, indent=2), encoding="utf-8")
        raise SystemExit(f"Fundai API returned HTTP {r.status_code}; see error.json")
    payload = r.json()
    (OUT / f"page_{pages+1}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = payload.get("data") or []
    all_rows.extend(rows)
    pages += 1
    cursor = payload.get("next_cursor")
    if not cursor: break
    params = {"cursor": cursor}
    if pages >= 20: raise SystemExit("Safety stop: more than 20 pages; inspect output before continuing.")

# Normalize source events, then reconstruct best bid/ask as each level changes.
fields = ["time","level","bid_price_rial","bid_volume","bid_orders","ask_price_rial","ask_volume","ask_orders"]
with (OUT / "depth_events.csv").open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
    for row in all_rows: w.writerow({k:row.get(k) for k in fields})

book = {side:{} for side in ("bid","ask")}
snapshots = []
for row in sorted(all_rows, key=lambda x:(x.get("time") or "", int(x.get("level") or 99))):
    level = int(row.get("level") or 0)
    if not 1 <= level <= 5: continue
    for side, price_key, vol_key, orders_key in (
        ("bid","bid_price_rial","bid_volume","bid_orders"),
        ("ask","ask_price_rial","ask_volume","ask_orders")):
        price = row.get(price_key)
        if price is None:
            book[side].pop(level, None)
        else:
            book[side][level] = {"price":float(price),"volume":row.get(vol_key),"orders":row.get(orders_key)}
    bid = book["bid"].get(1,{}).get("price")
    ask = book["ask"].get(1,{}).get("price")
    spread = ((ask-bid)/((ask+bid)/2)*100) if bid and ask and ask >= bid else None
    snapshots.append({"time":row.get("time"),"changed_level":level,"best_bid_rial":bid,"best_ask_rial":ask,"spread_pct":spread})

with (OUT / "reconstructed_spread.csv").open("w", newline="", encoding="utf-8-sig") as f:
    cols = ["time","changed_level","best_bid_rial","best_ask_rial","spread_pct"]
    w=csv.DictWriter(f,fieldnames=cols); w.writeheader(); w.writerows(snapshots)

meta = payload.get("meta") or {}
valid_spreads = [x["spread_pct"] for x in snapshots if x["spread_pct"] is not None]
summary = {
    "symbol_requested": SYMBOL, "company_slug": slug, "date_requested": DATE, "pages": pages,
    "event_rows": len(all_rows), "distinct_times": len({x.get("time") for x in all_rows if x.get("time")}),
    "levels_seen": sorted({x.get("level") for x in all_rows if x.get("level") is not None}),
    "rows_with_time": sum(bool(x.get("time")) for x in all_rows),
    "meta": meta, "credit_headers": headers_seen,
    "reconstructed_states": len(snapshots), "states_with_valid_best_bid_ask": len(valid_spreads),
    "spread_min_pct": min(valid_spreads) if valid_spreads else None,
    "spread_median_pct": sorted(valid_spreads)[len(valid_spreads)//2] if valid_spreads else None,
    "spread_max_pct": max(valid_spreads) if valid_spreads else None,
    "interpretation": "Historical event stream; spread reconstructed from latest level-1 bid/ask after each level update. Not an exchange fill simulation."
}
(OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=2))
