#!/usr/bin/env python3
"""Probe TSETMC historical OHLC/value/order-book endpoints without inventing data."""
import json, time
from pathlib import Path
from urllib.parse import quote
import requests

HOSTS = ["https://cdn.tsetmc.com", "https://www.tsetmc.com", "https://old.tsetmc.com"]
SYMBOLS = ["عیار", "مثقال", "کهربا"]
HEADERS = {"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36","Accept":"application/json,text/plain,*/*"}
TIMEOUT=18

def request(session,url):
    try:
        r=session.get(url,timeout=TIMEOUT)
        body=r.text[:1000]
        try: data=r.json()
        except Exception: data=None
        return {"status":r.status_code,"bytes":len(r.content),"json":isinstance(data,(dict,list)),
                "keys":list(data.keys())[:30] if isinstance(data,dict) else None,
                "sample":data if isinstance(data,list) else None,
                "error":None,"body_prefix":None if isinstance(data,(dict,list)) else body[:250]}
    except Exception as e:
        return {"status":None,"bytes":0,"json":False,"error":type(e).__name__+": "+str(e)[:250]}

def main():
    s=requests.Session(); s.headers.update(HEADERS)
    out={"purpose":"connectivity and endpoint schema probe only; not a backtest","hosts":{}}
    for host in HOSTS:
        h={}
        urls=[
          host+"/api/Fund/GetFunds/5",
          host+"/api/Instrument/GetInstrumentSearch/"+quote("عیار"),
          host+"/api/ClosingPrice/GetTradeTop/CommodityFund/0/9999",
          host+"/tsev2/data/InstTradeHistory.aspx?i=0&Top=999999&A=0",
        ]
        for url in urls:
            h[url]=request(s,url); time.sleep(.15)
        out["hosts"][host]=h
    Path("backtest-output").mkdir(exist_ok=True)
    Path("backtest-output/tsetmc_endpoint_probe.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
    for host,h in out["hosts"].items():
        print("\n"+host)
        for url,r in h.items(): print(r["status"],r["bytes"],r.get("keys"),r.get("error") or r.get("body_prefix"))
if __name__=="__main__": main()
