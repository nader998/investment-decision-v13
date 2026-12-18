#!/usr/bin/env python3
"""Low-cost FundAI account/catalog probe; only free metadata endpoints, no market-history downloads."""
import json, os, sys
from pathlib import Path
import requests

BASE = "https://fundai.ir/api/data/v1"
KEY = os.environ.get("FUNDAI_API_KEY", "").strip()
OUT = Path("backtest-output")
OUT.mkdir(exist_ok=True)

def unwrap_data(payload):
    return payload.get("data") if isinstance(payload, dict) and "data" in payload else payload

def safe_limits(value):
    if not isinstance(value, dict):
        return None
    allowed = ("tier", "per_minute", "per_day", "concurrency", "repeat_grace_seconds", "idempotency_hours", "next_tier", "night")
    return {k: value[k] for k in allowed if k in value}


def _payload_rows(payload):
    if not isinstance(payload, dict):
        return [], None, {}
    data = payload.get("data", [])
    if isinstance(data, dict):
        data = data.get("results", data.get("items", []))
    if not isinstance(data, list):
        data = []
    return data, payload.get("next_cursor"), payload.get("meta", {}) if isinstance(payload.get("meta"), dict) else {}

def _int_header(response, name):
    try:
        return int(float(response.headers.get(name, "0")))
    except (TypeError, ValueError):
        return 0

def run_three_fund_market_probe(session, symbol_lookups):
    """Fetch daily OHLC/volume/value and one-day order-book history for three funds.
    Hard ceiling: 90 credits total (75 for at most 250 price rows per fund + 15 for
    one order-book day per fund). No intraday trades are downloaded.
    """
    symbols = ("عیار", "آتش", "کهربا")
    start_date, end_date = "2026-03-21", "2026-12-16"
    report = {
        "period": {"from": start_date, "to": end_date},
        "symbols": {},
        "policy": "Daily prices limited to 250 rows per fund; order-book history limited to one most-recent returned trading day per fund; maximum planned charge 90 credits.",
        "daily_price_total_credits": 0,
        "depth_total_credits": 0,
    }
    try:
        me = session.get(BASE + "/me/", timeout=20)
        me.raise_for_status()
        account = unwrap_data(me.json())
        remaining = int(account.get("credits", 0)) if isinstance(account, dict) else 0
    except Exception as exc:
        report["account_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        return report

    all_prices, all_depth, spread_summaries = [], [], []
    lookup_by_symbol = {x.get("symbol_query"): x for x in symbol_lookups}
    for symbol in symbols:
        lookup = lookup_by_symbol.get(symbol, {})
        matches = lookup.get("matches", [])
        if not matches or not matches[0].get("slug"):
            report["symbols"][symbol] = {"status": "NO_VERIFIED_SLUG"}
            continue
        slug = matches[0]["slug"]
        if remaining <= 0:
            report["symbols"][symbol] = {"status": "SKIPPED_NO_CREDITS"}
            continue
        try:
            response = session.get(
                f"{BASE}/companies/{slug}/prices/",
                params={"from": start_date, "to": end_date, "limit": 250},
                timeout=45,
            )
            item = {"slug": slug, "prices_http_status": response.status_code}
            item["prices_credits_charged"] = _int_header(response, "X-Credits-Charged")
            if response.headers.get("X-Credits-Remaining") is not None:
                remaining = _int_header(response, "X-Credits-Remaining")
            if not response.ok:
                item["status"] = "PRICE_REQUEST_FAILED"
                item["error"] = response.text[:200]
                report["symbols"][symbol] = item
                continue
            payload = response.json()
            rows, cursor, meta = _payload_rows(payload)
            # Follow any remaining page while the endpoint's short repeat window is open.
            while cursor:
                page = session.get(
                    f"{BASE}/companies/{slug}/prices/",
                    params={"from": start_date, "to": end_date, "limit": 250, "cursor": cursor},
                    timeout=45,
                )
                if not page.ok:
                    item["pagination_error"] = f"HTTP {page.status_code}: {page.text[:160]}"
                    break
                page_rows, cursor, page_meta = _payload_rows(page.json())
                rows.extend(page_rows)
                meta = page_meta or meta
            item.update({
                "status": "OK",
                "price_rows": len(rows),
                "date_min": min((str(x.get("date")) for x in rows if x.get("date")), default=None),
                "date_max": max((str(x.get("date")) for x in rows if x.get("date")), default=None),
                "price_meta": meta,
            })
            report["daily_price_total_credits"] += item["prices_credits_charged"]
            for row in rows:
                all_prices.append({"symbol": symbol, "slug": slug, **row})
            report["symbols"][symbol] = item
        except Exception as exc:
            report["symbols"][symbol] = {"slug": slug, "status": "PRICE_REQUEST_ERROR", "error": f"{type(exc).__name__}: {str(exc)[:180]}"}

    # Order-book data is much more expensive: one sample day per symbol only.
    # Three samples cost at most 15 credits; skip unless the balance can cover all three.
    try:
        me2 = session.get(BASE + "/me/", timeout=20)
        me2.raise_for_status()
        account2 = unwrap_data(me2.json())
        remaining = int(account2.get("credits", remaining)) if isinstance(account2, dict) else remaining
    except Exception:
        pass

    if remaining >= 15:
        for symbol in symbols:
            item = report["symbols"].get(symbol, {})
            slug = item.get("slug")
            rows = [x for x in all_prices if x.get("symbol") == symbol and x.get("date")]
            if not slug or not rows:
                continue
            sample_date = max(str(x["date"]) for x in rows)
            try:
                response = session.get(
                    f"{BASE}/companies/{slug}/depth/history/",
                    params={"date": sample_date, "limit": 5000},
                    timeout=45,
                )
                depth_item = {"http_status": response.status_code, "date": sample_date,
                              "credits_charged": _int_header(response, "X-Credits-Charged")}
                if response.headers.get("X-Credits-Remaining") is not None:
                    remaining = _int_header(response, "X-Credits-Remaining")
                if response.ok:
                    payload = response.json()
                    depth_rows, cursor, meta = _payload_rows(payload)
                    while cursor:
                        page = session.get(
                            f"{BASE}/companies/{slug}/depth/history/",
                            params={"limit": 5000, "cursor": cursor},
                            timeout=45,
                        )
                        if not page.ok:
                            depth_item["pagination_error"] = f"HTTP {page.status_code}: {page.text[:160]}"
                            break
                        page_rows, cursor, page_meta = _payload_rows(page.json())
                        depth_rows.extend(page_rows)
                        meta = page_meta or meta
                    valid_spreads = []
                    for row in depth_rows:
                        if int(row.get("level") or 0) != 1:
                            continue
                        bid, ask = row.get("bid_price_rial"), row.get("ask_price_rial")
                        if bid is None or ask is None or float(bid) <= 0 or float(ask) <= 0:
                            continue
                        mid = (float(bid) + float(ask)) / 2
                        valid_spreads.append((float(ask) - float(bid)) / mid * 100 if mid else None)
                        all_depth.append({"symbol": symbol, "slug": slug, "date": sample_date, **row})
                    valid_spreads = [x for x in valid_spreads if x is not None]
                    depth_item.update({"status": "OK", "rows": len(depth_rows),
                                       "level1_spread_observations": len(valid_spreads), "meta": meta})
                    if valid_spreads:
                        spread_summaries.append({
                            "symbol": symbol, "date": sample_date,
                            "observations": len(valid_spreads),
                            "spread_median_pct": round(float(sorted(valid_spreads)[len(valid_spreads)//2]), 6),
                            "spread_min_pct": round(float(min(valid_spreads)), 6),
                            "spread_max_pct": round(float(max(valid_spreads)), 6),
                        })
                    report["depth_total_credits"] += depth_item["credits_charged"]
                else:
                    depth_item.update({"status": "REQUEST_FAILED", "error": response.text[:200]})
                item["depth_sample"] = depth_item
            except Exception as exc:
                item["depth_sample"] = {"status": "REQUEST_ERROR", "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    else:
        report["depth_skipped_reason"] = f"Only {remaining} credits remain; three one-day samples require 15."

    def write_csv(path, rows):
        if not rows:
            Path(path).write_text("", encoding="utf-8")
            return
        import csv
        keys = sorted({k for row in rows for k in row.keys()})
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=keys, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    write_csv(OUT / "fundai_prices_3funds.csv", all_prices)
    write_csv(OUT / "fundai_depth_sample_3funds.csv", all_depth)
    write_csv(OUT / "fundai_depth_spread_summary.csv", spread_summaries)
    report["daily_price_rows_total"] = len(all_prices)
    report["depth_rows_total"] = len(all_depth)
    report["spread_sample_summary"] = spread_summaries
    report["credits_remaining_after_probe"] = remaining
    (OUT / "fundai_stage2_summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("FundAI stage 2: " + json.dumps({
        "daily_price_rows_total": report["daily_price_rows_total"],
        "daily_price_total_credits": report["daily_price_total_credits"],
        "depth_rows_total": report["depth_rows_total"],
        "depth_total_credits": report["depth_total_credits"],
        "credits_remaining_after_probe": remaining,
        "symbols": {k: {"status": v.get("status"), "price_rows": v.get("price_rows"),
                        "depth": v.get("depth_sample", {}).get("status")} for k, v in report["symbols"].items()},
    }, ensure_ascii=False), flush=True)
    return report

def main():
    if not KEY:
        print("ERROR: FUNDAI_API_KEY is not configured.")
        return 2
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {KEY}", "Accept": "application/json", "User-Agent": "gold-fund-backtest-probe/1.1"})
    report = {"purpose": "FundAI account/catalog probe plus capped three-fund daily OHLC/value and one-day order-book source test", "base_url": BASE, "checks": {}}
    endpoints = (("account", "/me/"), ("datasets", "/datasets/"), ("companies", "/companies/"))
    for name, endpoint in endpoints:
        try:
            response = session.get(BASE + endpoint, timeout=25)
            item = {"http_status": response.status_code, "content_type": response.headers.get("Content-Type", ""), "ok": response.ok}
            for h in ("X-Credits-Charged", "X-Credits-Remaining", "X-Credits-Cost", "X-Credits-Per-Rows", "X-Sandbox"):
                if h in response.headers:
                    item[h.lower().replace("-", "_")] = response.headers[h]
            try:
                payload = response.json()
                data = unwrap_data(payload)
                item["response_type"] = type(payload).__name__
                if isinstance(data, dict):
                    item["data_keys"] = sorted(str(k) for k in data.keys())
                    if name == "account":
                        for k in ("credits", "used_today"):
                            if isinstance(data.get(k), (str, int, float, bool, type(None))):
                                item[k] = data[k]
                        if "limits" in data:
                            item["limits"] = safe_limits(data["limits"])
                        key_info = data.get("key")
                        if isinstance(key_info, dict):
                            item["key_type"] = key_info.get("type")
                            item["sandbox"] = key_info.get("sandbox")
                    elif name == "datasets":
                        rows = data.get("results", data.get("datasets", data.get("items", [])))
                        if isinstance(rows, list):
                            item["dataset_count"] = len(rows)
                            fields = ("key", "group", "kind", "method", "path", "unit", "per", "cost", "per_rows", "max_limit", "available")
                            item["datasets"] = [{k: row[k] for k in fields if k in row and isinstance(row[k], (str, int, float, bool, type(None)))} for row in rows[:150] if isinstance(row, dict)]
                elif isinstance(data, list):
                    item["item_count"] = len(data)
                    if name == "datasets":
                        fields = ("key", "group", "kind", "method", "path", "unit", "per", "cost", "per_rows", "max_limit", "available")
                        item["datasets"] = [{k: row[k] for k in fields if k in row and isinstance(row[k], (str, int, float, bool, type(None)))} for row in data[:150] if isinstance(row, dict)]
                    elif name == "companies":
                        fields = ("slug", "symbol", "name", "company_type", "market", "industry")
                        item["companies"] = [{k: row[k] for k in fields if k in row and isinstance(row[k], (str, int, float, bool, type(None)))} for row in data[:200] if isinstance(row, dict)]
                print(f"{name}: HTTP {response.status_code}; data_type={type(data).__name__}; keys={item.get('data_keys', [])}; count={item.get('dataset_count', item.get('item_count', 'n/a'))}")
            except ValueError:
                item["body_prefix"] = response.text[:200]
            report["checks"][name] = item
        except requests.RequestException as exc:
            report["checks"][name] = {"error_type": type(exc).__name__, "error": str(exc)[:180]}
            print(f"{name}: request error: {type(exc).__name__}: {str(exc)[:150]}")
    # Targeted free symbol lookups: the default company page is cursor-paginated,
    # so absence from its first page does not prove a fund is unsupported.
    symbol_lookups = []
    for symbol in ("عیار", "آتش", "کهربا"):
        try:
            response = session.get(BASE + "/companies/", params={"symbol": symbol}, timeout=20)
            row = {"symbol_query": symbol, "http_status": response.status_code, "ok": response.ok}
            for h in ("X-Credits-Charged", "X-Credits-Remaining"):
                if h in response.headers:
                    row[h.lower().replace("-", "_")] = response.headers[h]
            if response.ok:
                payload = response.json()
                data = unwrap_data(payload)
                if isinstance(data, dict):
                    rows = data.get("results", data.get("companies", data.get("items", data.get("data", []))))
                    row["response_keys"] = sorted(str(k) for k in data.keys())
                    row["next_cursor_present"] = bool(data.get("next_cursor"))
                else:
                    rows = data
                if isinstance(rows, list):
                    row["match_count"] = len(rows)
                    row["matches"] = [
                        {k: item[k] for k in ("slug", "symbol", "name") if k in item}
                        for item in rows[:20] if isinstance(item, dict)
                    ]
            symbol_lookups.append(row)
        except (requests.RequestException, ValueError) as exc:
            symbol_lookups.append({"symbol_query": symbol, "error_type": type(exc).__name__, "error": str(exc)[:160]})
    report["symbol_lookups"] = symbol_lookups
    report["stage2_market_data"] = run_three_fund_market_probe(session, symbol_lookups)
    (OUT / "fundai_probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    statuses = [v.get("http_status") for v in report["checks"].values()]
    statuses.extend(v.get("http_status") for v in symbol_lookups if "http_status" in v)
    return 0 if statuses and all(s is not None and 200 <= s < 300 for s in statuses) else 1

if __name__ == "__main__":
    sys.exit(main())
