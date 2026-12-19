#!/usr/bin/env python3
"""One-symbol, one-day FundAI depth-history test. Hard cap: 5 credits.
Authorized test run: one symbol (عیار), one date (2026-12-17), no retries.
"""
import json, os, re, sys
from pathlib import Path
import requests

BASE = "https://fundai.ir/api/data/v1"
SYMBOL = "عیار"
DATE = "2026-12-17"  # recent completed Tehran trading day
MAX_CREDITS = 5
OUT = Path("backtest-output")
OUT.mkdir(exist_ok=True)
TRANS = str.maketrans({"ي":"ی","ى":"ی","ك":"ک"})

def norm(v):
    return re.sub(r"[\u0640\-_]", "", str(v or "").translate(TRANS).replace("\u200c","").replace(" ","")).lower()

def unwrap(x):
    return x.get("data", x) if isinstance(x, dict) else x

def charged(r):
    try: return int(float(r.headers.get("X-Credits-Charged","0")))
    except (TypeError,ValueError): return 0

def save(report, payload=None):
    (OUT/"fundai_one_day_depth_test_summary.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if payload is not None:
        (OUT/"fundai_one_day_depth_test_response.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf-8")

def main():
    key=os.environ.get("FUNDAI_API_KEY","").strip()
    if not key:
        save({"status":"SKIPPED_NO_API_KEY","symbol":SYMBOL,"date":DATE})
        return 2
    s=requests.Session()
    s.headers.update({"Authorization":f"Bearer {key}","Accept":"application/json","User-Agent":"personal-gold-fund-depth-test/1.0"})
    try:
        me=s.get(BASE+"/me/",timeout=20)
        me.raise_for_status()
        account=unwrap(me.json())
        balance=int(account.get("credits",0)) if isinstance(account,dict) else 0
    except Exception as e:
        save({"status":"ACCOUNT_CHECK_FAILED","error":type(e).__name__+": "+str(e)[:160]})
        return 1
    report={"symbol":SYMBOL,"date":DATE,"max_credits_authorized":MAX_CREDITS,"starting_credits":balance}
    if balance<MAX_CREDITS:
        report.update({"status":"SKIPPED_INSUFFICIENT_BALANCE","credits_charged":0})
        save(report)
        print(json.dumps(report,ensure_ascii=False))
        return 0
    try:
        q=s.get(BASE+"/companies/",params={"symbol":SYMBOL},timeout=20)
        q.raise_for_status()
        data=unwrap(q.json())
        if isinstance(data,dict):
            data=data.get("results",data.get("items",data.get("companies",[])))
        data=data if isinstance(data,list) else []
        exact=[x for x in data if isinstance(x,dict) and norm(x.get("symbol"))==norm(SYMBOL)]
        if len(exact)!=1 or not exact[0].get("slug"):
            report.update({"status":"SKIPPED_NO_UNIQUE_SYMBOL","matches":len(exact),"credits_charged":0})
            save(report,q.json())
            print(json.dumps(report,ensure_ascii=False))
            return 0
        slug=str(exact[0]["slug"])
        report["slug"]=slug
        # Exactly one billable request; no retry and no pagination.
        r=s.get(f"{BASE}/companies/{slug}/depth/history/",params={"date":DATE},timeout=60)
        cost=charged(r)
        report["credits_charged"]=cost
        report["http_status"]=r.status_code
        report["credits_remaining_header"]=r.headers.get("X-Credits-Remaining")
        if cost>MAX_CREDITS:
            report["status"]="PROVIDER_CHARGED_ABOVE_AUTHORIZED_CAP"
        else:
            r.raise_for_status()
            payload=r.json()
            rows=unwrap(payload)
            if isinstance(rows,dict):
                rows=rows.get("results",rows.get("items",[]))
            rows=rows if isinstance(rows,list) else []
            report.update({"status":"SUCCESS" if rows else "SUCCESS_EMPTY_DATA",
                           "rows":len(rows),
                           "first_timestamp":rows[0].get("time") if rows and isinstance(rows[0],dict) else None,
                           "last_timestamp":rows[-1].get("time") if rows and isinstance(rows[-1],dict) else None})
            save(report,payload)
        print(json.dumps(report,ensure_ascii=False))
        return 0 if report.get("status") in ("SUCCESS","SUCCESS_EMPTY_DATA") else 1
    except Exception as e:
        report.update({"status":"REQUEST_FAILED","error":type(e).__name__+": "+str(e)[:180]})
        save(report)
        print(json.dumps(report,ensure_ascii=False))
        return 1

if __name__=="__main__":
    sys.exit(main())
