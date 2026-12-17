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

import jdatetime
import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE = "https://bourseeye.com"
TSETMC = "https://cdn.tsetmc.com/api"
FUNDS = {
    "عیار": ("1521", "صندوق طلای عیار مفید"), "مثقال": ("1058", "صندوق طلای مثقال آگاه"),
    "کهربا": ("1281", "صندوق طلای کهربا کاریزما"), "گنج": ("1370", "گنج"),
    "گوهر": ("1264", "صندوق طلای گوهر کیان"), "ریتون": ("1273", "صندوق طلای ریتون پاسارگاد"),
    "امرالد": ("1421", "صندوق طلای امرالد کیمیا"), "آلتون": ("1525", "صندوق طلای آلتون آسمان"),
    "گلدا": ("1424", "صندوق طلای گلدا پاداش"), "رزترنج": ("1208", "صندوق طلای رز ترنج"),
    "زمرد": ("1278", "صندوق طلای زمرد بیدار"), "آتش": ("1318", "صندوق طلای آتش فیروزه"),
    "جواهر": ("984", "صندوق طلای جواهر زاگرس"), "جامطلا": ("1365", "صندوق جام طلا فارابی"),
    "زرفام": ("1105", "صندوق طلای زرفام آشنا"), "زروان": ("1382", "صندوق طلای زروان ویستا"),
    "لیان": ("1422", "صندوق طلای لیان معیار"), "درخشان": ("1338", "صندوق طلای درخشان آبان"),
    "ناب": ("1355", "صندوق طلای ناب نهایت نگر"), "تابش": ("1291", "صندوق طلای تابش تمدن"),
    "نفیس": ("998", "صندوق طلای نفیس صبا"), "زرگر": ("1360", "صندوق طلای زرگر کارآمد"),
    "قیراط": ("1002", "صندوق طلای قیراط دماوند"), "رزگلد": ("1244", "صندوق طلای رزگلد آرمان آتی"),
    "همیان": ("1161", "صندوق طلای همیان سپهر"), "میراث": ("1375", "صندوق طلای میراث کوروش"),
    "گلدیس": ("1311", "صندوق طلای گلدیس نوین"), "درنا": ("1336", "صندوق طلای درنا آرکا"),
    "نگینفارس": ("1371", "صندوق طلای نگین فارس"),
}
TRANS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٬،٫", "01234567890123456789,,.")
MONTHS = {
    "فروردین": 1, "اردیبهشت": 2, "خرداد": 3, "تیر": 4, "مرداد": 5, "شهریور": 6,
    "مهر": 7, "آبان": 8, "آذر": 9, "دی": 10, "بهمن": 11, "اسفند": 12,
}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
    "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.7",
}

def norm(s: str) -> str:
    s = str(s).translate(TRANS).replace("ي", "ی").replace("ك", "ک")
    return re.sub(r"[\s‌ـ\-_]+", "", s).strip().lower()

def number(s: str):
    s = str(s).translate(TRANS).replace(",", "").replace("٬", "").replace("\u00a0", " ").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group())
    except ValueError:
        return None

def jalali_key(s: str):
    """Return Gregorian YYYYMMDD for numeric or Persian month-name Jalali dates."""
    value = str(s).translate(TRANS).replace("\u200c", " ").replace("\u200f", " ")
    value = re.sub(r"\s+", " ", value).strip()
    m = re.search(r"(14\d{2})\s*[/\-.]\s*(\d{1,2})\s*[/\-.]\s*(\d{1,2})", value)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.search(r"(\d{1,2})\s+([\u0600-\u06FF]+)\s+(14\d{2})", value)
        if not m:
            return None
        d, month_name, y = int(m.group(1)), m.group(2), int(m.group(3))
        month_name = month_name.replace("ي", "ی").replace("ك", "ک")
        mo = MONTHS.get(month_name)
        if mo is None:
            return None
    try:
        return jdatetime.date(y, mo, d).togregorian().strftime("%Y%m%d")
    except (ValueError, TypeError):
        return None

def get(session, url, timeout=30):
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
    # The previously used GetTradeTop/CommodityFund route timed out on the runner.
    # Try the TSETMC fund registry first; only exact symbol matches are accepted.
    errors = []
    endpoints = [
        f"{TSETMC}/Fund/GetFunds/5",
        f"{TSETMC}/ClosingPrice/GetTradeTop/CommodityFund/0/9999",
    ]
    for url in endpoints:
        try:
            data = get(session, url).json()
            rows = find_array(data, {"funds", "fund", "items", "tradeTop"})
            out = {}
            for item in rows:
                inst = item.get("instrument") or item
                symbol = (inst.get("lVal18AFC") or inst.get("symbol") or
                          inst.get("Symbol") or inst.get("mfName") or inst.get("fundName") or "")
                code = (inst.get("insCode") or inst.get("inscode") or
                        item.get("insCode") or item.get("inscode"))
                if code and norm(symbol) in {norm(x) for x in FUNDS}:
                    out[norm(symbol)] = {"symbol": symbol, "insCode": str(code)}
            if out:
                return out, None
            errors.append(f"{url}: response parsed but no exact instrument matches")
        except Exception as e:
            errors.append(f"{url}: {type(e).__name__}: {e}")
    return {}, " | ".join(errors)

def listing_funds(session):
    html = get(session, f"{BASE}/funds/gold").text
    soup = BeautifulSoup(html, "lxml")
    found = []
    seen = set()
    for a in soup.select("a[href]"):
        href = a.get("href", "")
        m = re.search(r"/funds/(\d+)/([^/?#]+)", href)
        label = a.get_text(" ", strip=True)
        if not m or not label:
            continue
        url = href if href.startswith("http") else BASE + href
        key = (m.group(1), url.rstrip("/"))
        if key in seen:
            continue
        seen.add(key)
        found.append({"id": m.group(1), "url": url.rstrip("/"), "label": label, "norm": norm(label)})
    return found

def resolve_fund_page(listing, fund_id, label, symbol):
    # Prefer the stored ID only if it is still present in the current listing.
    exact_id = [x for x in listing if x["id"] == str(fund_id)]
    if exact_id:
        return exact_id[0], "stored_id"
    wanted = {norm(symbol), norm(label)}
    exact = [x for x in listing if x["norm"] in wanted or any(w and w in x["norm"] for w in wanted)]
    if len(exact) == 1:
        return exact[0], "name_match"
    # Conservative fallback: compare distinctive name tokens; reject ties.
    scored = []
    for item in listing:
        score = max((100 if item["norm"] == w else
                     88 if len(w) >= 5 and (w in item["norm"] or item["norm"] in w) else 0)
                    for w in wanted)
        scored.append((score, item))
    scored.sort(key=lambda x: x[0], reverse=True)
    if scored and scored[0][0] >= 88 and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        return scored[0][1], "unique_name_match"
    return None, "not_found_or_ambiguous"

def header_kind(cell):
    x = re.sub(r"[\s‌ـ]+", "", str(cell)).lower()
    if "تاریخ" in x:
        return "date"
    if "قیمتپایانی" in x or ("قیمت" in x and "پایانی" in x):
        return "close"
    if "navابطال" in x or "navتعدیل" in x or "navتعديل" in x:
        return "nav"
    return None

def bourseeye_history(session, page):
    url = page["url"] + "/history"
    response = get(session, url)
    soup = BeautifulSoup(response.text, "lxml")
    diagnostics = []
    for table_no, table in enumerate(soup.select("table")):
        trs = table.select("tr")
        for header_at, tr in enumerate(trs[:12]):
            cells = [x.get_text(" ", strip=True) for x in tr.select("th,td")]
            kinds = [header_kind(x) for x in cells]
            indexes = {kind: next((i for i, k in enumerate(kinds) if k == kind), -1)
                       for kind in ("date", "nav", "close")}
            if min(indexes.values()) < 0:
                continue
            rows = []
            for row in trs[header_at + 1:]:
                vals = [x.get_text(" ", strip=True) for x in row.select("td,th")]
                if len(vals) <= max(indexes.values()):
                    continue
                date = jalali_key(vals[indexes["date"]])
                nav = number(vals[indexes["nav"]])
                close = number(vals[indexes["close"]])
                if date and nav is not None and nav > 0:
                    rows.append({"date": date, "date_jalali": vals[indexes["date"]],
                                 "close": close if close and close > 0 else None, "nav": nav})
            if rows:
                # Deduplicate by date; prefer a row with a closing price.
                by_date = {}
                for row in rows:
                    old = by_date.get(row["date"])
                    if old is None or (old["close"] is None and row["close"] is not None):
                        by_date[row["date"]] = row
                result = sorted(by_date.values(), key=lambda x: x["date"])
                return url, result, {"table_index": table_no, "header": cells, "rows_parsed": len(result)}
            diagnostics.append({"table_index": table_no, "header": cells, "reason": "header found but no valid date/NAV rows"})
    raise RuntimeError("no valid history table; " + json.dumps(diagnostics[:3], ensure_ascii=False))

def tsetmc_daily(session, inscode):
    url = f"{TSETMC}/ClosingPrice/GetClosingPriceDailyList/{inscode}/60"
    data = get(session, url).json()
    rows = find_array(data, {"closingPriceDaily"})
    out = []
    for row in rows:
        day = row.get("dEven")
        close = row.get("pClosing")
        if day and close and float(close) > 0:
            out.append({"date": str(int(day)), "close_tsetmc_toman": float(close) / 10})
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output")
    ap.add_argument("--pause", type=float, default=0.25)
    ap.add_argument("--limit", type=int, default=29)
    args = ap.parse_args()
    outdir = Path(args.out); outdir.mkdir(parents=True, exist_ok=True)
    s = requests.Session(); s.headers.update(HEADERS)
    started = datetime.now(timezone.utc).isoformat()
    report, all_rows = [], []
    try:
        listing = listing_funds(s)
        listing_error = None
    except Exception as e:
        listing = []
        listing_error = f"{type(e).__name__}: {e}"
    try:
        instruments, tsetmc_error = tsetmc_instruments(s)
    except Exception as e:
        instruments, tsetmc_error = {}, f"{type(e).__name__}: {e}"

    for symbol, (fund_id, label) in list(FUNDS.items())[:max(1, args.limit)]:
        row = {"symbol": symbol, "configured_bourseeye_id": fund_id,
               "tsetmc_inscode": instruments.get(norm(symbol), {}).get("insCode")}
        page, resolution = resolve_fund_page(listing, fund_id, label, symbol)
        row["bourseeye_resolution"] = resolution
        if page:
            row.update({"resolved_bourseeye_id": page["id"], "resolved_name": page["label"]})
            try:
                url, hist, parse_info = bourseeye_history(s, page)
                row.update({"bourseeye_status": "OK", "bourseeye_rows": len(hist),
                            "bourseeye_url": url, "parser_info": json.dumps(parse_info, ensure_ascii=False)})
                tmap = {}
                if row["tsetmc_inscode"]:
                    try:
                        daily = tsetmc_daily(s, row["tsetmc_inscode"])
                        tmap = {x["date"]: x["close_tsetmc_toman"] for x in daily}
                        row.update({"tsetmc_status": "OK", "tsetmc_rows": len(daily)})
                    except Exception as e:
                        row.update({"tsetmc_status": "ERROR", "tsetmc_error": f"{type(e).__name__}: {e}"})
                else:
                    row["tsetmc_status"] = "NO_SYMBOL_MATCH"
                for x in hist:
                    all_rows.append({"symbol": symbol, "bourseeye_id": page["id"],
                                     "bourseeye_name": page["label"], **x,
                                     "tsetmc_close_toman": tmap.get(x["date"])})
            except Exception as e:
                row.update({"bourseeye_status": "ERROR", "error": f"{type(e).__name__}: {e}"})
        else:
            row.update({"bourseeye_status": "NOT_FOUND", "error": "fund not uniquely present in current gold-fund listing"})
        report.append(row)
        print(f'{symbol}: BE={row.get("bourseeye_status")} ({row.get("bourseeye_rows",0)} rows), '
              f'TSETMC={row.get("tsetmc_status","not tested")}', flush=True)
        time.sleep(max(0, args.pause))

    pd.DataFrame(report).to_csv(outdir / "source_audit.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(all_rows).to_csv(outdir / "bourseeye_history.csv", index=False, encoding="utf-8-sig")
    metadata = {
        "started_utc": started, "finished_utc": datetime.now(timezone.utc).isoformat(),
        "expected_funds": len(FUNDS), "tested_funds": len(report),
        "bourseeye_listing_error": listing_error, "bourseeye_listing_count": len(listing),
        "tsetmc_listing_error": tsetmc_error,
        "bourseeye_ok": sum(x.get("bourseeye_status") == "OK" for x in report),
        "bourseeye_rows": sum(x.get("bourseeye_rows", 0) for x in report),
        "tsetmc_ok": sum(x.get("tsetmc_status") == "OK" for x in report),
        "note": "Source/data-coverage diagnostic only; not a backtest or trading recommendation."
    }
    (outdir / "diagnostic_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    return 0 if metadata["bourseeye_ok"] > 0 else 2

if __name__ == "__main__":
    sys.exit(main())
