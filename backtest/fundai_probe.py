#!/usr/bin/env python3
"""Low-cost FundAI authentication and catalog probe; does not download price history."""
import json, os, sys
from pathlib import Path
import requests

BASE = "https://fundai.ir/api/data/v1"
KEY = os.environ.get("FUNDAI_API_KEY", "").strip()
OUT = Path("backtest-output")
OUT.mkdir(exist_ok=True)

def main():
    if not KEY:
        print("ERROR: FUNDAI_API_KEY is not configured.")
        return 2
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {KEY}", "Accept": "application/json", "User-Agent": "gold-fund-backtest-probe/1.0"})
    report = {"purpose": "authentication and dataset catalog probe only; no historical price downloads", "base_url": BASE, "checks": {}}
    for name, endpoint in (("account", "/me/"), ("datasets", "/datasets/")):
        try:
            response = session.get(BASE + endpoint, timeout=25)
            item = {"http_status": response.status_code, "content_type": response.headers.get("Content-Type", ""), "ok": response.ok}
            try:
                data = response.json()
                item["response_type"] = type(data).__name__
                if isinstance(data, dict):
                    item["top_level_keys"] = sorted(str(k) for k in data.keys())
                    # Keep only non-sensitive quota/usage metadata; never dump tokens or account identifiers.
                    for key in ("credits", "remaining_credits", "used_credits", "rate_limit", "requests_remaining", "sandbox"):
                        if key in data and isinstance(data[key], (str, int, float, bool, type(None))):
                            item[key] = data[key]
                    if name == "datasets":
                        rows = data.get("results", data.get("datasets", data.get("data", [])))
                        if isinstance(rows, list):
                            item["dataset_count"] = len(rows)
                            item["datasets"] = [
                                {k: row.get(k) for k in ("id", "slug", "name", "title", "description", "available", "symbol", "frequency") if k in row and isinstance(row.get(k), (str, int, float, bool, type(None)))}
                                for row in rows[:100] if isinstance(row, dict)
                            ]
                elif isinstance(data, list):
                    item["item_count"] = len(data)
                    item["sample_items"] = [
                        {k: row.get(k) for k in ("id", "slug", "name", "title", "description", "available", "symbol", "frequency") if k in row and isinstance(row.get(k), (str, int, float, bool, type(None)))}
                        for row in data[:100] if isinstance(row, dict)
                    ]
            except ValueError:
                item["body_prefix"] = response.text[:300]
            report["checks"][name] = item
            print(f"{name}: HTTP {response.status_code}; response_type={item.get('response_type', 'non-json')}; keys={item.get('top_level_keys', [])}")
        except requests.RequestException as exc:
            report["checks"][name] = {"error_type": type(exc).__name__, "error": str(exc)[:250]}
            print(f"{name}: request error: {type(exc).__name__}: {str(exc)[:180]}")
    Path(OUT / "fundai_probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    statuses = [v.get("http_status") for v in report["checks"].values()]
    return 0 if statuses and all(s is not None and 200 <= s < 300 for s in statuses) else 1

if __name__ == "__main__":
    sys.exit(main())
