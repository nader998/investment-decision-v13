#!/usr/bin/env python3
"""Bounded FundAI OHLC download for three additional gold funds; never re-fetch the first three."""
import csv, json, os, re, sys, time
from pathlib import Path
import requests

BASE = "https://fundai.ir/api/data/v1"
KEY = os.environ.get("FUNDAI_API_KEY", "").strip()
OUT = Path("backtest-output")
OUT.mkdir(exist_ok=True)
# Three verified symbols from the current Bourseeye paired-coverage audit; excludes عیار، آتش، کهربا.
SYMBOLS = ["مثقال", "گوهر", "ریتون"]
FROM_DATE, TO_DATE = "2026-03-21", "2026-12-16"
MAX_ROWS_PER_SYMBOL = 250
MAX_TOTAL_CREDITS = 90
# Previous successful OHLC batch charged 24 credits per symbol; reserve 30 to avoid overruns.
ESTIMATED_PER_SYMBOL = 30
TRANS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک"})

def norm(value):
    value = str(value or "").translate(TRANS).replace("\u200c", "").replace(" ", "")
    return re.sub(r"[\u0640\-_]", "", value).strip().lower()

def unwrap(payload):
    return payload.get("data", payload) if isinstance(payload, dict) else payload

def rows_from(payload):
    data = unwrap(payload)
    if isinstance(data, dict):
        data = data.get("results", data.get("items", data.get("companies", [])))
    return data if isinstance(data, list) else []

def credits(account):
    data = unwrap(account)
    if isinstance(data, dict):
        try: return int(data.get("credits", 0))
        except (TypeError, ValueError): pass
    return 0

def charged(response):
    try: return int(float(response.headers.get("X-Credits-Charged", "0")))
    except (TypeError, ValueError): return 0

def remaining_header(response, fallback):
    try: return int(float(response.headers.get("X-Credits-Remaining", fallback)))
    except (TypeError, ValueError): return fallback

def write_csv(path, records):
    if not records:
        Path(path).write_text("", encoding="utf-8")
        return
    keys = sorted({key for item in records for key in item})
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)

def main():
    if not KEY:
        print("ERROR: FUNDAI_API_KEY is not configured.")
        return 2
    session = requests.Session()
    session.headers.update({"Authorization": f"Bearer {KEY}", "Accept": "application/json",
                            "User-Agent": "gold-fund-backtest-ten-fund-stage/1.0"})
    report = {"period": {"from": FROM_DATE, "to": TO_DATE},
              "symbols_requested": SYMBOLS, "max_total_credits": MAX_TOTAL_CREDITS,
              "symbols": {}, "credits_charged_total": 0}
    try:
        me = session.get(BASE + "/me/", timeout=25)
        me.raise_for_status()
        balance = credits(me.json())
    except Exception as exc:
        report["status"] = "ACCOUNT_CHECK_FAILED"
        report["error"] = f"{type(exc).__name__}: {str(exc)[:180]}"
        (OUT / "fundai_three_fund_summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 1
    report["starting_credits"] = balance
    if balance < MAX_TOTAL_CREDITS:
        report["status"] = "SKIPPED_INSUFFICIENT_BALANCE"
        report["error"] = f"Need at least {MAX_TOTAL_CREDITS} credits for the capped three-symbol batch; balance is {balance}."
        (OUT / "fundai_ten_fund_summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0

    all_prices = []
    remaining = balance
    for symbol in SYMBOLS:
        item = {"symbol": symbol}
        try:
            lookup = session.get(BASE + "/companies/", params={"symbol": symbol}, timeout=25)
            lookup.raise_for_status()
            matches = rows_from(lookup.json())
            exact = [x for x in matches if isinstance(x, dict) and
                     (norm(x.get("symbol")) == norm(symbol) or norm(x.get("name")) == norm(symbol))]
            if len(exact) != 1 or not exact[0].get("slug"):
                item.update({"status": "NO_UNIQUE_EXACT_FUNDAI_MATCH", "matches_seen": len(matches)})
                report["symbols"][symbol] = item
                continue
            slug = str(exact[0]["slug"])
            item["slug"] = slug
        except Exception as exc:
            item.update({"status": "SYMBOL_LOOKUP_FAILED", "error": f"{type(exc).__name__}: {str(exc)[:150]}"})
            report["symbols"][symbol] = item
            continue

        if remaining < ESTIMATED_PER_SYMBOL or report["credits_charged_total"] + ESTIMATED_PER_SYMBOL > MAX_TOTAL_CREDITS:
            item["status"] = "SKIPPED_CREDIT_GUARD"
            report["symbols"][symbol] = item
            continue
        try:
            response = session.get(f"{BASE}/companies/{slug}/prices/",
                                   params={"from": FROM_DATE, "to": TO_DATE, "limit": MAX_ROWS_PER_SYMBOL},
                                   timeout=60)
            item["http_status"] = response.status_code
            item["credits_charged"] = charged(response)
            remaining = remaining_header(response, remaining - item["credits_charged"])
            report["credits_charged_total"] += item["credits_charged"]
            if report["credits_charged_total"] > MAX_TOTAL_CREDITS:
                item["status"] = "BUDGET_CAP_EXCEEDED_BY_PROVIDER"
                report["symbols"][symbol] = item
                break
            response.raise_for_status()
            payload = response.json()
            data = unwrap(payload)
            meta = payload.get("meta", {}) if isinstance(payload, dict) else {}
            if isinstance(data, dict):
                price_rows = data.get("results", data.get("items", []))
                next_cursor = data.get("next_cursor")
            else:
                price_rows, next_cursor = data, None
            if not isinstance(price_rows, list):
                price_rows = []
            price_rows = price_rows[:MAX_ROWS_PER_SYMBOL]
            item.update({"status": "OK", "rows": len(price_rows),
                         "first_date": min((str(x.get("date")) for x in price_rows if x.get("date")), default=None),
                         "last_date": max((str(x.get("date")) for x in price_rows if x.get("date")), default=None),
                         "pagination_remaining": bool(next_cursor), "meta": meta})
            for row in price_rows:
                if isinstance(row, dict):
                    all_prices.append({"symbol": symbol, "slug": slug, **row})
            report["symbols"][symbol] = item
            print(f"{symbol}: {item['status']} rows={len(price_rows)} charged={item['credits_charged']} remaining={remaining}", flush=True)
        except Exception as exc:
            item.update({"status": "PRICE_DOWNLOAD_FAILED", "error": f"{type(exc).__name__}: {str(exc)[:180]}"})
            report["symbols"][symbol] = item
        time.sleep(0.25)

    write_csv(OUT / "fundai_prices_3_additional_funds.csv", all_prices)
    report["downloaded_rows_total"] = len(all_prices)
    report["credits_remaining_reported"] = remaining
    report["successful_symbols"] = sum(x.get("status") == "OK" for x in report["symbols"].values())
    report["status"] = "COMPLETED_WITH_RESULTS" if report["successful_symbols"] else "NO_SYMBOL_DATA_DOWNLOADED"
    (OUT / "fundai_ten_fund_summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "starting_credits", "credits_charged_total",
                                               "credits_remaining_reported", "downloaded_rows_total",
                                               "successful_symbols")}, ensure_ascii=False), flush=True)
    return 0 if report["successful_symbols"] else 1

if __name__ == "__main__":
    sys.exit(main())
