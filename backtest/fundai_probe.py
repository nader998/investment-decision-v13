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

def main():
    if not KEY:
        print("ERROR: FUNDAI_API_KEY is not configured.")
        return 2
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {KEY}", "Accept": "application/json", "User-Agent": "gold-fund-backtest-probe/1.1"})
    report = {"purpose": "free FundAI account/catalog/company metadata only; no historical market data downloads", "base_url": BASE, "checks": {}}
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
    (OUT / "fundai_probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    statuses = [v.get("http_status") for v in report["checks"].values()]
    statuses.extend(v.get("http_status") for v in symbol_lookups if "http_status" in v)
    return 0 if statuses and all(s is not None and 200 <= s < 300 for s in statuses) else 1

if __name__ == "__main__":
    sys.exit(main())
