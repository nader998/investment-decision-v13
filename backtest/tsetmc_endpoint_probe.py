#!/usr/bin/env python3
"""Connectivity/schema probe for TSETMC and its alternate public gateways.
No paid APIs, no FundAI calls, and no fabricated data.
"""
import json, time
from pathlib import Path
from urllib.parse import quote
import requests

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
    "Referer": "https://www.tsetmc.com/",
}
TIMEOUT = 9
INS = "17914401175772326"  # known liquid instrument, schema/connectivity test only
HOST_ENDPOINTS = {
    "cdn.tsetmc.com": [
        f"https://cdn.tsetmc.com/api/Fund/GetFunds/5",
        f"https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/{quote('عیار')}",
        f"https://cdn.tsetmc.com/api/ClosingPrice/GetChartData/{INS}/D",
        f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{INS}/0",
    ],
    "cdn10.tsetmc.com": [
        f"https://cdn10.tsetmc.com/api/Fund/GetFunds/5",
        f"https://cdn10.tsetmc.com/api/Instrument/GetInstrumentSearch/{quote('عیار')}",
        f"https://cdn10.tsetmc.com/api/ClosingPrice/GetChartData/{INS}/D",
        f"https://cdn10.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{INS}/0",
    ],
    "cdn2.tsetmc.com": [
        f"https://cdn2.tsetmc.com/api/Fund/GetFunds/5",
        f"https://cdn2.tsetmc.com/api/Instrument/GetInstrumentSearch/{quote('عیار')}",
        f"https://cdn2.tsetmc.com/api/ClosingPrice/GetChartData/{INS}/D",
    ],
    "www.tsetmc.com": [
        "https://www.tsetmc.com/api/Fund/GetFunds/5",
        f"https://www.tsetmc.com/api/Instrument/GetInstrumentSearch/{quote('عیار')}",
    ],
    "webgw.tse.ir": [
        "https://webgw.tse.ir/InstrumentProvider/api/v1/MarketWatch/MarketWatchCash/fa",
    ],
}
def probe(session, url):
    started = time.monotonic()
    try:
        r = session.get(url, timeout=TIMEOUT)
        body = r.content or b""
        try:
            data = r.json()
            keys = list(data.keys())[:20] if isinstance(data, dict) else ["list"]
            count = None
            if isinstance(data, dict):
                for v in data.values():
                    if isinstance(v, list):
                        count = len(v); break
            elif isinstance(data, list):
                count = len(data)
            sample = json.dumps(data, ensure_ascii=False)[:500]
        except Exception:
            keys, count, sample = [], None, (r.text or "")[:250]
        return {
            "http_status": r.status_code, "bytes": len(body),
            "content_type": r.headers.get("content-type"),
            "json_keys": keys, "record_count_hint": count,
            "sample": sample, "error": None,
            "elapsed_seconds": round(time.monotonic()-started, 2),
            "final_url": r.url,
        }
    except Exception as e:
        return {
            "http_status": None, "bytes": 0, "content_type": None,
            "json_keys": [], "record_count_hint": None, "sample": None,
            "error": type(e).__name__ + ": " + str(e)[:300],
            "elapsed_seconds": round(time.monotonic()-started, 2),
        }

def main():
    session = requests.Session()
    session.headers.update(HEADERS)
    out = {
        "purpose": "free connectivity and response-schema probe; not a historical data download or backtest",
        "tested_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "hosts": {},
    }
    for host, urls in HOST_ENDPOINTS.items():
        results = {}
        for url in urls:
            results[url] = probe(session, url)
            print(host, results[url]["http_status"], results[url]["bytes"],
                  results[url]["error"] or results[url]["json_keys"])
            time.sleep(0.2)
        out["hosts"][host] = results
    Path("backtest-output").mkdir(exist_ok=True)
    Path("backtest-output/tsetmc_alternate_gateway_probe.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    summary = {
        host: {
            "tested": len(results),
            "reachable": sum(1 for x in results.values() if x["http_status"] is not None),
            "json_or_data": sum(1 for x in results.values()
                                if x["http_status"] == 200 and x["bytes"] > 0),
        } for host, results in out["hosts"].items()
    }
    print("SUMMARY", json.dumps(summary, ensure_ascii=False))

if __name__ == "__main__":
    main()
