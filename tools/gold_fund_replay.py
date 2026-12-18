import csv, json, os, re, time
from pathlib import Path
from datetime import date
import requests
from bs4 import BeautifulSoup

BASE = "https://cdn.tsetmc.com/api"
FUNDS = [
("عیار","1521"),("مثقال","1058"),("کهربا","1281"),("گنج","1370"),("گوهر","1264"),
("ریتون","1273"),("امرالد","1421"),("آلتون","1525"),("گلدا","1424"),("رز ترنج","1208"),
("زمرد","1278"),("آتش","1318"),("جواهر","984"),("جام طلا","1365"),("زرفام","1105"),
("زروان","1382"),("لیان","1422"),("درخشان","1338"),("ناب","1355"),("تابش","1291"),
("نفیس","998"),("زرگر","1360"),("قیراط","1002"),("رزگلد","1244"),("همیان","1161"),
("میراث","1375"),("گلدیس","1311"),("درنا","1336"),("نگین فارس","1371")
]
S = requests.Session()
S.headers.update({"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
                  "Accept":"application/json,text/html,*/*","Referer":"https://www.tsetmc.com/"})
def get_json(url):
    r=S.get(url,timeout=(4,8)); r.raise_for_status(); return r.json()
def digits(s):
    return str(s).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
def jalali_to_gregorian(jy,jm,jd):
    jy-=979; days=365*jy+(jy//33)*8+((jy%33+3)//4)+79
    days += (jm-1)*31 if jm<=7 else 186+(jm-7)*30
    days += jd-1
    gy=1600+400*(days//146097); days%=146097
    if days>36524:
        gy+=100*((days-1)//36524); days=(days-1)%36524
        if days>=365: days+=1
    gy+=4*(days//1461); days%=1461
    if days>365:
        gy+=(days-1)//365; days=(days-1)%365
    gd=days+1
    leap=gy%4==0 and (gy%100!=0 or gy%400==0)
    ml=[31,29 if leap else 28,31,30,31,30,31,31,30,31,30,31]
    gm=1
    while gm<=12 and gd>ml[gm-1]: gd-=ml[gm-1]; gm+=1
    return f"{gy:04d}{gm:02d}{gd:02d}"
def parse_date(s):
    s=digits(s).strip()
    m=re.search(r"(\d{1,2})\s+([\u0600-\u06FF]+)\s+(\d{4})",s)
    if not m: return None
    months={"فروردین":1,"اردیبهشت":2,"خرداد":3,"تیر":4,"مرداد":5,"شهریور":6,
            "مهر":7,"آبان":8,"آذر":9,"دی":10,"بهمن":11,"اسفند":12}
    mo=months.get(m.group(2))
    if not mo: return None
    try: return jalali_to_gregorian(int(m.group(3)),mo,int(m.group(1)))
    except: return None
def num(s):
    s=digits(s).replace("٬","").replace(",","").replace("٫",".").replace(" ","").replace("−","-")
    m=re.search(r"-?\d+(?:\.\d+)?",s)
    try: return float(m.group()) if m else None
    except: return None
def get_inscode(symbol):
    data=get_json(f"{BASE}/Instrument/GetInstrumentSearch/{requests.utils.quote(symbol)}")
    arr=data if isinstance(data,list) else next((v for v in data.values() if isinstance(v,list)),[])
    matches=[]
    for x in arr:
        if not isinstance(x,dict): continue
        sym=x.get("lVal18AFC") or x.get("symbol") or ""
        if re.sub(r"\s+","",sym)==re.sub(r"\s+","",symbol):
            code=x.get("insCode") or x.get("inscode")
            if code: matches.append(str(code))
    return matches[0] if len(set(matches))==1 else None
def prices(ins):
    root=get_json(f"{BASE}/ClosingPrice/GetClosingPriceDailyList/{ins}/180")
    rows=root.get("closingPriceDaily",[])
    out={}
    for x in rows:
        try:
            d=str(int(x["dEven"])); c=float(x["pClosing"])/10
            if c>0: out[d]={"close":c,"high":float(x["pMax"])/10 if x.get("pMax") else None,
                            "low":float(x["pMin"])/10 if x.get("pMin") else None}
        except: pass
    return out
def navs(fid):
    url=f"https://bourseeye.com/funds/{fid}/history"
    r=S.get(url,timeout=(4,8)); r.raise_for_status()
    soup=BeautifulSoup(r.text,"html.parser")
    for table in soup.select("table"):
        rows=table.select("tr")
        hi=None; indexes=None
        for i,row in enumerate(rows[:8]):
            h=[c.get_text(" ",strip=True).replace("\u200c"," ") for c in row.select("th,td")]
            if len(h)>=3 and any("تاریخ" in z for z in h) and any(("NAV تعدیل" in z or "NAV ابطال" in z) for z in h) and any("قیمت پایانی" in z for z in h):
                indexes=(next(j for j,z in enumerate(h) if "تاریخ" in z),
                         next(j for j,z in enumerate(h) if "NAV تعدیل" in z) if any("NAV تعدیل" in z for z in h) else next(j for j,z in enumerate(h) if "NAV ابطال" in z),
                         next(j for j,z in enumerate(h) if "قیمت پایانی" in z)); hi=i; break
        if indexes is None: continue
        out={}
        for row in rows[hi+1:]:
            cells=[c.get_text(" ",strip=True) for c in row.select("td,th")]
            if len(cells)<=max(indexes): continue
            d=parse_date(cells[indexes[0]]); n=num(cells[indexes[1]])
            if d and n and n>0: out[d]=n
        if out: return out
    raise RuntimeError("NAV history table not parsed")
def levels(closes):
    # Same formula as GoldFundTradeLevels.kt, input oldest-to-newest.
    w=closes[-20:]; moves=[abs(closes[i]-closes[i-1]) for i in range(len(closes)-15,len(closes))]
    if len(w)<20 or len(moves)<10: return None
    support=min(w); current=closes[-1]; avg=sum(moves)/len(moves)
    e1=min(current,max(support,current-.5*avg))
    e2=min(e1,max(support*.995,current-avg))
    stop=min(support-.5*avg,e2-1.5*avg)
    if stop<=0 or stop>=e2 or e2>=e1: return None
    risk=e1-stop
    return e1,e2,stop,e1+1.5*risk,e1+2.5*risk
def main():
    Path("output").mkdir(exist_ok=True)
    cov=[]; sigs=[]
    for name,fid in FUNDS:
        print(f"START {name}",flush=True)
        row={"fund":name,"bourseeye_id":fid,"status":"","paired":0,"signals":0}
        try:
            ins=get_inscode(name)
            if not ins: raise RuntimeError("TSETMC instrument code unresolved uniquely")
            px=prices(ins); nv=navs(fid)
            dates=sorted(set(px)&set(nv))
            bars=[(d,px[d]["close"],nv[d],px[d]["high"],px[d]["low"]) for d in dates]
            row.update(inscode=ins,paired=len(bars),status="OK")
            for i in range(59,len(bars)-1):
                window=bars[i-59:i+1]
                if any(b[2] is None or b[2]<=0 for b in window): continue
                prem=[(b[1]/b[2]-1)*100 for b in window]
                pct=sum(v<=prem[-1] for v in prem)/60*100
                if pct>25: continue
                if i<15 or (bars[i][2]/bars[i-15][2]-1)*100<0: continue
                if i<5: continue
                today,yday,prev=bars[i],bars[i-1],bars[i-2]
                corr_ref=max(b[1] for b in bars[i-5:i-2])
                today_ref=max(b[1] for b in bars[i-3:i])
                if not (yday[1]<=corr_ref*.985 and today[1]<=today_ref*.985 and today[1]>yday[1] and yday[1]<prev[1]): continue
                # Snapshot levels use the 60 closes ending on the signal day.
                lv=levels([b[1] for b in bars[max(0,i-59):i+1]])
                if not lv: continue
                e1,e2,sl,t1,t2=lv
                future=bars[i+1:i+11]
                # Entries/targets/stops are price-touch assumptions. If stop and target
                # are both touched in one session, stop is conservatively counted first.
                entry1=entry2=False; active=False; outcome="not_entered"; exit_date=""
                exit_price=None; target1=False; target2=False; stop_hit=False
                for f in future:
                    d,cl,nav,hi,lo=f
                    hi=hi or cl; lo=lo or cl
                    if not entry1 and lo<=e1: entry1=True; active=True
                    if not entry2 and lo<=e2: entry2=True; active=True
                    if active:
                        if lo<=sl:
                            stop_hit=True; outcome="stop"; exit_date=d; exit_price=sl; break
                        if hi>=t2:
                            target2=True; outcome="target2"; exit_date=d; exit_price=t2; break
                        if hi>=t1:
                            target1=True
                            if not target2: outcome="target1_touched"
                    if (entry1 or entry2) and len(future)>=1 and d==future[-1][0]:
                        if outcome=="not_entered": outcome="open_no_entry"
                        elif outcome=="target1_touched": outcome="open_after_target1"
                horizons={}
                for h in (1,3,5,10):
                    f=bars[i+1:i+1+h]
                    horizons[str(h)+"d_close_return_pct"]=round((f[-1][1]/today[1]-1)*100,4) if len(f)==h else None
                sigs.append({"fund":name,"signal_date":today[0],"signal_close":today[1],
                    "bubble_percentile":round(pct,2),"nav_return_15d_pct":round((today[2]/bars[i-15][2]-1)*100,3),
                    "entry1":round(e1,2),"entry2":round(e2,2),"stop_loss":round(sl,2),
                    "target1":round(t1,2),"target2":round(t2,2),"entry1_touched_next_10d":entry1,
                    "entry2_touched_next_10d":entry2,"stop_hit":stop_hit,"target1_touched":target1,
                    "target2_hit":target2,"simulated_outcome":outcome,"exit_date":exit_date,
                    "exit_price":exit_price,**horizons})
                row["signals"]+=1
        except Exception as e:
            row["status"]="ERROR: "+str(e)[:180]
        cov.append(row)
        print(f'{name}: {row["status"]}; paired={row["paired"]}; signals={row["signals"]}',flush=True)
        time.sleep(.15)
    with open("output/coverage.csv","w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=sorted({k for x in cov for k in x})); w.writeheader(); w.writerows(cov)
    with open("output/signals.csv","w",newline="",encoding="utf-8-sig") as f:
        fields=sorted({k for x in sigs for k in x}) if sigs else ["fund","signal_date"]
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(sigs)
    summary={"funds":len(FUNDS),"funds_with_data":sum(x["status"]=="OK" for x in cov),
             "paired_fund_count_ge_60":sum(x["paired"]>=60 for x in cov),
             "reconstructed_signals":len(sigs),
             "warning":"Signals are reconstructed from historical rules, not archived actual alerts. Intraday sequence is unknown; same-day stop is prioritized conservatively. Entry touches are based on daily low."}
    Path("output/summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__": main()
