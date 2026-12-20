import csv, json, os, re, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests

BASES = ["https://cdn.tsetmc.com", "https://www.tsetmc.com"]
HEADERS = {"User-Agent":"Mozilla/5.0 (compatible; research-probe/1.0)", "Referer":"https://www.tsetmc.com/"}
S = requests.Session(); S.headers.update(HEADERS)
OUT = "tsetmc_spread_probe"
os.makedirs(OUT, exist_ok=True)

def get(url):
    try:
        r=S.get(url,timeout=25)
        ct=r.headers.get("content-type","")
        try: data=r.json()
        except Exception: data=r.text[:1000]
        return {"url":url,"status":r.status_code,"content_type":ct,"data":data}
    except Exception as e:
        return {"url":url,"error":str(e)}

def walk(x, found):
    if isinstance(x,dict):
        keys={str(k).lower():k for k in x}
        symbol_key=keys.get("lval18aFC") or keys.get("symbol") or keys.get("insname")
        ins_key=keys.get("inscode") or keys.get("ins_code")
        if ins_key:
            sym=str(x.get(symbol_key,"")) if symbol_key else ""
            found.append((str(x[ins_key]),sym,x))
        for v in x.values(): walk(v,found)
    elif isinstance(x,list):
        for v in x: walk(v,found)

# Search the official market-data host for the Persian symbol.
search_attempts=[]
for base in BASES:
    for path in ["/api/Instrument/GetInstrumentSearch/عیار",
                 "/api/Instrument/GetInstrumentSearch/عيار",
                 "/api/Instrument/GetInstrumentSearch/"]:
        z=get(base+path); search_attempts.append(z)
        if z.get("status")==200 and isinstance(z.get("data"),(dict,list)):
            found=[]; walk(z["data"],found)
            exact=[q for q in found if "عیار" in q[1] or "عيار" in q[1]]
            if exact:
                inscode=exact[0][0]; break
    else: continue
    break
else:
    inscode=None

with open(f"{OUT}/search_probe.json","w",encoding="utf-8") as f:
    json.dump(search_attempts,f,ensure_ascii=False,indent=2,default=str)

# If search response did not expose a symbol, inspect common TSETMC instrument lookup endpoint.
if not inscode:
    # Search output remains diagnostic; don't guess an InsCode.
    summary={"symbol":"عیار","inscode":None,"reason":"Could not resolve exact InsCode from official search responses"}
    with open(f"{OUT}/summary.json","w",encoding="utf-8") as f: json.dump(summary,f,ensure_ascii=False,indent=2)
    print(json.dumps(summary,ensure_ascii=False)); sys.exit(0)

now=datetime.now(ZoneInfo("Asia/Tehran")).date()
dates=[]
for i in range(1,46):
    d=now-timedelta(days=i)
    if d.weekday()!=3: # Friday in Gregorian calendar
        dates.append(d.strftime("%Y%m%d"))
probes=[]; rows=[]
for ds in dates:
    # TSETMC BestLimits archive endpoint; test both documented host aliases.
    z=get(f"https://cdn.tsetmc.com/api/BestLimits/{inscode}/{ds}")
    probes.append({k:v for k,v in z.items() if k!="data"})
    data=z.get("data")
    if z.get("status")==200 and isinstance(data,(dict,list)):
        with open(f"{OUT}/raw_{ds}.json","w",encoding="utf-8") as f: json.dump(data,f,ensure_ascii=False,indent=2)
        # Keep raw rows for later schema verification. No guessed field mapping.
        arr=data if isinstance(data,list) else next((v for v in data.values() if isinstance(v,list)),[])
        for item in arr:
            if isinstance(item,dict):
                rows.append({"date":ds,"raw_json":json.dumps(item,ensure_ascii=False)})
    time.sleep(0.15)

with open(f"{OUT}/bestlimits_raw.csv","w",newline="",encoding="utf-8-sig") as f:
    w=csv.DictWriter(f,fieldnames=["date","raw_json"]); w.writeheader(); w.writerows(rows)
summary={"symbol":"عیار","inscode":inscode,"calendar_days_checked":len(dates),
         "http_200_days":sum(1 for p in probes if p.get("status")==200),
         "rows_captured":len(rows),"endpoint":"https://cdn.tsetmc.com/api/BestLimits/{InsCode}/{YYYYMMDD}",
         "note":"Raw payloads retained; spread calculation intentionally withheld until schema and timestamp semantics are verified."}
with open(f"{OUT}/summary.json","w",encoding="utf-8") as f: json.dump(summary,f,ensure_ascii=False,indent=2)
with open(f"{OUT}/endpoint_probe.json","w",encoding="utf-8") as f: json.dump(probes,f,ensure_ascii=False,indent=2)
print(json.dumps(summary,ensure_ascii=False))
