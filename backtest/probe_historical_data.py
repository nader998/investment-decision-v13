#!/usr/bin/env python3
"""Probe historical price/NAV availability for the 29 verified gold funds.

This is a diagnostic only: it does not calculate or fabricate backtest results.
Run: python backtest/probe_historical_data.py --output backtest/probe-report.json
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

FUNDS = {
    "عیار": ("1521", "ayaar"),
    "مثقال": ("1058", "mesghal"),
    "کهربا": ("1281", "kahroba"),
    "گنج": ("1370", "ganj"),
    "گوهر": ("1264", "gohar"),
    "ریتون": ("1273", "ritoon"),
    "امرالد": ("1421", "emerald"),
    "آلتون": ("1525", "alton"),
    "گلدا": ("1424", "golda"),
    "رزترنج": ("1208", "roz-tarنج"),
    "زمرد": ("1278", "zomorod"),
    "آتش": ("1318", "atash"),
    "جواهر": ("984", "javaher"),
    "جامطلا": ("1365", "jam-tala"),
    "زرفام": ("1105", "zarfam"),
    "زروان": ("1382", "zarvan"),
    "لیان": ("1422", "lian"),
    "درخشان": ("1338", "derakhshan"),
    "ناب": ("1355", "nab"),
    "تابش": ("1291", "tabesh"),
    "نفیس": ("998", "nafis"),
    "زرگر": ("1360", "zargar"),
    "قیراط": ("1002", "qirat"),
    "رزگلد": ("1244", "rosegold"),
    "همیان": ("1161", "hamian"),
    "میراث": ("1375", "miras"),
    "گلدیس": ("1311", "goldis"),
    "درنا": ("1336", "dorna"),
    "نگین فارس": ("1371", "negin-fars"),
}

def fetch(url: str, timeout: int = 25) -> tuple[int | None, str, str | None]:
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; GoldFundBacktestDataProbe/1.0)",
        "Accept": "application/json,text/html,*/*",
    })
    try:
        with urlopen(req, timeout=timeout) as response:
            raw = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            return response.status, raw.decode(charset, errors="replace"), None
    except Exception as exc:  # diagnostic report must preserve per-endpoint failures
        return None, "", f"{type(exc).__name__}: {exc}"

def inspect_payload(body: str) -> dict[str, Any]:
    result: dict[str, Any] = {"bytes": len(body), "json": False, "date_like_tokens": 0}
    try:
        data = json.loads(body)
        result["json"] = True
        result["top_level_type"] = type(data).__name__
        if isinstance(data, dict):
            result["top_level_keys"] = list(data.keys())[:30]
            # Report only structural hints, not assumed field meanings.
            for key, value in data.items():
                if isinstance(value, list):
                    result["arrays"] = result.get("arrays", [])
                    result["arrays"].append({"key": key, "length": len(value)})
        elif isinstance(data, list):
            result["array_length"] = len(data)
            if data and isinstance(data[0], dict):
                result["first_item_keys"] = list(data[0].keys())[:40]
    except json.JSONDecodeError:
        result["html_title"] = next(iter(re.findall(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)), None)
    result["date_like_tokens"] = len(re.findall(r"20\\d{2}[-/]\\d{1,2}[-/]\\d{1,2}", body))
    return result

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="backtest/probe-report.json")
    parser.add_argument("--delay", type=float, default=0.25)
    args = parser.parse_args()

    report: dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "endpoint availability and payload structure only; not a backtest",
        "fund_count": len(FUNDS),
        "funds": {},
    }
    for name, (fund_id, slug) in FUNDS.items():
        page_url = f"https://bourseeye.com/funds/{fund_id}/{slug}/history"
        status, body, error = fetch(page_url)
        item: dict[str, Any] = {
            "bourseeye_id": fund_id,
            "history_page": {"url": page_url, "http_status": status, "error": error},
        }
        if status == 200:
            item["history_page"]["payload"] = inspect_payload(body)
            # Search page markup for referenced API endpoints; do not assume one.
            refs = sorted(set(re.findall(
                r"""(?:https?:)?\\?/\\?/[^"'\\s<>]+|(?:/api/)[^"'\\s<>]+""",
                body
            )))
            item["history_page"]["endpoint_reference_hints"] = refs[:40]
        report["funds"][name] = item
        time.sleep(args.delay)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved diagnostic report: {output}")
    print(f"Funds checked: {len(FUNDS)}")
    print("No signal reconstruction or performance figures were calculated.")

if __name__ == "__main__":
    main()
