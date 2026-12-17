#!/usr/bin/env python3
"""Download and audit historical gold-fund data; no signals are fabricated."""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE = "https://bourseeye.com"
TSETMC = "https://cdn.tsetmc.com/api"
FUNDS = {
    "عیار": ("1521", "عیار"), "مثقال": ("1058", "مثقال"),
    "کهربا": ("1281", "کهربا"), "گنج": ("1370", "گنج"),
    "گوهر": ("1264", "گوهر"), "ریتون": ("1273", "ریتون"),
    "امرالد": ("1421", "امرالد"), "آلتون": ("1525", "آلتون"),
    "گلدا": ("1424", "گلدا"), "رزترنج": ("1208", "رز ترنج"),
    "زمرد": ("1278", "زمرد"), "آتش": ("1318", "آتش"),
    "جواهر": ("984", "جواهر"), "جامطلا": ("1365", "جام طلا"),
    "زرفام": ("1105", "زرفام"), "زروان": ("1382", "زروان"),
    "لیان": ("1422", "لیان"), "درخشان": ("1338", "درخشان"),
    "ناب": ("1355", "ناب"), "تابش": ("1291", "تابش"),
    "نفیس": ("998", "نفیس"), "زرگر": ("1360", "زرگر"),
    "قیراط": ("1002", "قیراط"), "رزگلد": ("1244", "رزگلد"),
    "همیان": ("1161", "همیان"), "میراث": ("1375", "میراث"),
    "گلدیس": ("1311", "گلدیس"), "درنا": ("1336", "درنا"),
    "نگینفارس": ("1371", "نگین فارس"),
}
TRANS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٬،", "01234567890123456789,,")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}

def norm(s: str) -> str:
    s = str(s).translate(TRANS).replace("ي", "ی").replace("ك", "ک")
    return re.sub(r"[\s‌ـ\-_]+", "", s).strip()

def number(s: str):
    s = str(s).translate(TRANS).replace(",", "").replace("٬", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group())
    except ValueError:
        return None

def jalali_key(s: str):
    s = str(s).translate(TRANS)
    m = re.search(r"(14\d{2})\s*[/\-]\s*(\d{1,2})\s*[/\-]\s*(\d{1,2})", s)
    if not m:
        return None
    y, mo, d = map(int, m.groups())
    return f"{y:04d}{mo:02d}{d:02d}"

def get(session, url, timeout=25):
    r = session.get(url, timeout=timeout)
    r.raise_for_status()
    return r

def find_array(obj, names):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k.lower() in {x.lower() for x in names} and isinstance(v, list):
                return v
        for v in obj.values():
            found = find_array(v, names) if isinstance(v, (dict, list)) else []
            if found:
                return found
    return []

def tsetmc_instruments(session):
    url = f"{TSETMC}/ClosingPrice/GetTradeTop/CommodityFund/0/9999"
    data = get(session, url).json()
    rows = find_array(data, {"tradeTop", "funds"})
    out = {}
    for item in rows:
        inst = item.get("instrument") or item
        symbol = inst.get("lVal18AFC") or inst.get("symbol") or ""
        code = inst.get("insCode") or inst.get("inscode") or item.get("insCode")
        if code and norm(symbol) in {norm(x) for x in FUNDS}:
            out[norm(symbol)] = {"symbol": symbol, "insCode": str(code)}
    return out

def bourseeye_history(session, fund_id, label):
    listing = get(session, f"{BASE}/funds/gold")
    listing_soup = BeautifulSoup(listing.text, "lxml")
    href = None
    for a in listing_soup.select("a[href]"):
        candidate = a.get("href", "")
        m = re.search(r"/funds/(\\d+)/([^/?#]+)", candidate)
        if m and m.group(1) == str(fund_id):
            href = candidate if candidate.startswith("http") else BASE + candidate
            break
    if not href:
        raise RuntimeError("fund ID not found in current Bourseeye gold listing")
    url = href.rstrip("/") + "/history"
    response = get(session, url)
    soup = BeautifulSoup(response.text, "lxml")
    wanted_table = None
    header_cells = None
    for table in soup.select("table"):
        for tr in table.select("tr"):
            cells = [x.get_text(" ", strip=True).replace("\u200c", " ") for x in tr.select("th,td")]
            joined = " ".join(cells)
            if "تاریخ" in joined and ("NAV تعدیل" in joined or "NAV ابطال" in joined) and "قیمت پایانی" in joined:
                wanted_table, header_cells = table, cells
                break
        if wanted_table:
            break
    if not wanted_table:
        raise RuntimeError("expected history table headers not found")
    date_i = next((i for i,x in enumerate(header_cells) if "تاریخ" in x), -1)
    nav_i = next((i for i,x in enumerate(header_cells) if "NAV تعدیل" in x), -1)
    if nav_i < 0:
        nav_i = next((i for i,x in enumerate(header_cells) if "NAV ابطال" in x), -1)
    close_i = next((i for i,x in enumerate(header_cells) if "قیمت پایانی" in x), -1)
    rows = []
    trs = wanted_table.select("tr")
    header_at = next(i for i,tr in enumerate(trs) if [x.get_text(" ", strip=True).replace("\u200c", " ") for x in tr.select("th,td")] == header_cells)
    for tr in trs[header_at+1:]:
        cells = [x.get_text(" ", strip=True) for x in tr.select("td,th")]
        if len(cells) <= max(date_i, nav_i, close_i):
            continue
        date = jalali_key(cells[date_i])
        nav = number(cells[nav_i])
        close = number(cells[close_i])
        if date and nav and nav > 0:
            rows.append({"date_jalali": date, "close_bourseeye": close, "nav": nav})
    if not rows:
        raise RuntimeError("history table parsed but contained no valid date/NAV rows")
    return url, rows

def tsetmc_daily(session, inscode):
    url = f"{TSETMC}/ClosingPrice/GetClosingPriceDailyList/{inscode}/60"
    data = get(session, url).json()
    rows = find_array(data, {"closingPriceDaily"})
    out = []
    for row in rows:
        day = row.get("dEven")
        close = row.get("pClosing")
        if day and close and float(close) > 0:
            out.append({"date_tsetmc": str(int(day)), "close_tsetmc_toman": float(close)/10})
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output")
    ap.add_argument("--pause", type=float, default=0.4)
    ap.add_argument("--limit", type=int, default=29, help="diagnostic limit; defaults to all 29 funds")
    args = ap.parse_args()
    outdir = Path(args.out); outdir.mkdir(parents=True, exist_ok=True)
    s = requests.Session(); s.headers.update(HEADERS)
    started = datetime.now(timezone.utc).isoformat()
    report, all_rows = [], []
    try:
        instruments = tsetmc_instruments(s)
    except Exception as e:
        instruments = {}
        list_error = f"{type(e).__name__}: {e}"
    else:
        list_error = None

    for symbol, (fund_id, label) in list(FUNDS.items())[:max(1,args.limit)]:
        row = {"symbol": symbol, "bourseeye_id": fund_id, "tsetmc_inscode": instruments.get(norm(symbol), {}).get("insCode")}
        try:
            url, hist = bourseeye_history(s, fund_id, label)
            row.update({"bourseeye_status":"OK", "bourseeye_rows":len(hist), "bourseeye_url":url})
            tmap = {}
            if row["tsetmc_inscode"]:
                try:
                    daily = tsetmc_daily(s, row["tsetmc_inscode"])
                    tmap = {x["date_tsetmc"]:x["close_tsetmc_toman"] for x in daily}
                    row.update({"tsetmc_status":"OK", "tsetmc_rows":len(daily)})
                except Exception as e:
                    row.update({"tsetmc_status":"ERROR", "tsetmc_error":f"{type(e).__name__}: {e}"})
            else:
                row["tsetmc_status"] = "NO_SYMBOL_MATCH"
            for x in hist:
                all_rows.append({"symbol":symbol, "bourseeye_id":fund_id, **x})
        except Exception as e:
            row.update({"bourseeye_status":"ERROR", "error":f"{type(e).__name__}: {e}"})
        report.append(row)
        print(f'{symbol}: BE={row.get("bourseeye_status")} ({row.get("bourseeye_rows",0)} rows), TSETMC={row.get("tsetmc_status","not tested")}', flush=True)
        time.sleep(max(0,args.pause))

    pd.DataFrame(report).to_csv(outdir/"source_audit.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(all_rows).to_csv(outdir/"bourseeye_history.csv", index=False, encoding="utf-8-sig")
    metadata = {
        "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "expected_funds": len(FUNDS), "tested_funds": len(report),
        "tsetmc_listing_error": list_error,
        "bourseeye_ok": sum(x.get("bourseeye_status")=="OK" for x in report),
        "tsetmc_ok": sum(x.get("tsetmc_status")=="OK" for x in report),
        "note": "This is a source/data-coverage diagnostic only, not a backtest or trading recommendation."
    }
    (outdir/"diagnostic_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    if metadata["bourseeye_ok"] == 0:
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
