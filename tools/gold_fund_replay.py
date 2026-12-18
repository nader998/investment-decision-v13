import csv, json, re, time
from pathlib import Path
from datetime import date
import requests
from bs4 import BeautifulSoup

FUNDS = [
("عیار","1521"),("مثقال","1058"),("کهربا","1281"),("گنج","1370"),("گوهر","1264"),
("ریتون","1273"),("امرالد","1421"),("آلتون","1525"),("گلدا","1424"),("رز ترنج","1208"),
("زمرد","1278"),("آتش","1318"),("جواهر","984"),("جام طلا","1365"),("زرفام","1105"),
("زروان","1382"),("لیان","1422"),("درخشان","1338"),("ناب","1355"),("تابش","1291"),
("نفیس","998"),("زرگر","1360"),("قیراط","1002"),("رزگلد","1244"),("همیان","1161"),
("میراث","1375"),("گلدیس","1311"),("درنا","1336"),("نگین فارس","1371")
]
S=requests.Session()
S.headers.update({"User-Agent":"Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/124 Safari/537.36",
                  "Accept":"text/html,application/xhtml+xml","Accept-Language":"fa-IR,fa;q=0.9,en;q=0.7"})
MONTHS={"فروردین":1,"اردیبهشت":2,"خرداد":3,"تیر":4,"مرداد":5,"شهریور":6,
        "مهر":7,"آبان":8,"آذر":9,"دی":10,"بهمن":11,"اسفند":12}
def digits(s):
    return str(s).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩","01234567890123456789"))
def jalali_to_gregorian(jy,jm,jd):
    jy-=979; days=365*jy+(jy//33)*8+((jy%33+3)//4)+79
    days += (jm-1)*31 if jm<=6 else 186+(jm-7)*30
    days += jd-1
    gy=1600+400*(days//146097); days%=146097
    if days>36524:
        gy+=100*((days-1)//36524); days=(days-1)%36524
        if days>=365: days+=1
    gy+=4*(days//1461); days%=1461
    if days>365:
        gy+=(days-1)//365; days=(days-1)%365
    gd=days+1; leap=gy%4==0 and (gy%100!=0 or gy%400==0)
    ml=[31,29 if leap else 28,31,30,31,30,31,31,30,31,30,31]; gm=1
    while gm<=12 and gd>ml[gm-1]: gd-=ml[gm-1]; gm+=1
    return f"{gy:04d}{gm:02d}{gd:02d}"
def parse_date(s):
    s=digits(s).replace("\u200c"," ").strip()
    m=re.search(r"(\d{1,2})\s+([\u0600-\u06FF]+)\s+(\d{4})",s)
    if not m: return None
    mo=MONTHS.get(m.group(2))
    if not mo: return None
    try: return jalali_to_gregorian(int(m.group(3)),mo,int(m.group(1)))
    except: return None
def num(s):
    s=digits(s).replace("٬","").replace(",","").replace("٫",".").replace("\u00a0"," ").replace("−","-")
    s=re.sub(r"(?<=\d)\s+(?=\d)","",s)
    m=re.search(r"-?\d+(?:\.\d+)?",s)
    try: return float(m.group()) if m else None
    except: return None
def norm(s):
    return re.sub(r"[^\w]","",str(s).replace("ي","ی").replace("ك","ک").replace("\u200c","").lower())
def get_listing():
    r=S.get("https://bourseeye.com/funds/gold",timeout=(6,12)); r.raise_for_status()
    soup=BeautifulSoup(r.text,"html.parser")
    byid={}
    for a in soup.select("a[href]"):
        m=re.search(r"/funds/(\d+)/([^/?#]+)",a.get("href",""))
        if m: byid[m.group(1)]=a.get("href") if a.get("href","").startswith("http") else "https://bourseeye.com"+a.get("href")
    return byid
def history(fid, listing):
    base=listing.get(fid)
    if not base: raise RuntimeError("fund ID not found in Bourseeye gold listing")
    url=base.rstrip("/")+"/history"
    r=S.get(url,timeout=(6,12)); r.raise_for_status()
    soup=BeautifulSoup(r.text,"html.parser")
    for table in soup.select("table"):
        rows=table.select("tr"); hi=None; ix=None
        for i,row in enumerate(rows[:12]):
            h=[re.sub(r"\s+"," ",c.get_text(" ",strip=True).replace("\u200c"," ")) for c in row.select("th,td")]
            if len(h)>=3 and any("تاریخ" in z for z in h) and any(("NAV تعدیل" in z or "NAV ابطال" in z) for z in h) and any("قیمت پایانی" in z for z in h):
                ix=(next(j for j,z in enumerate(h) if "تاریخ" in z),
                    next((j for j,z in enumerate(h) if "NAV تعدیل" in z),next(j for j,z in enumerate(h) if "NAV ابطال" in z)),
                    next(j for j,z in enumerate(h) if "قیمت پایانی" in z)); hi=i; break
        if ix is None: continue
        out={}
        for row in rows[hi+1:]:
            cells=[c.get_text(" ",strip=True) for c in row.select("td,th")]
            if len(cells)<=max(ix): continue
            d=parse_date(cells[ix[0]]); nav=num(cells[ix[1]]); close=num(cells[ix[2]])
            if d and nav and nav>0 and close and close>0: out[d]={"close":close,"nav":nav}
        if out: return out
    raise RuntimeError("NAV/closing-price history table not parsed")
def levels(closes_newest):
    if len(closes_newest)<20:return None
    closes=[x for x in closes_newest[:60] if x and x>0]
    if len(closes)<20:return None
    support=min(closes[:20]); moves=[abs(newer-older) for newer,older in zip(closes[:15],closes[1:16])]
    if len(moves)<10:return None
    avg=sum(moves)/len(moves)
    if avg<=0: avg=closes[0]*.01
    current=closes[0]
    e1=min(current,max(support,current-.5*avg))
    e2=min(e1,max(support*.995,current-avg))
    if e1<=0 or e2<=0 or e2>=e1:return None
    stop=min(support-.5*avg,e2-1.5*avg)
    if stop<=0 or stop>=e2:return None
    risk=e1-stop
    return e1,e2,stop,e1+1.5*risk,e1+2.5*risk

def simulate_levels(signal, observations, horizon):
    cash=10.0; units=0.0; total_bought=0.0
    e1=e2=stop=t1=t2=expired=None
    status="در انتظار ورود"; done=False
    for d,p in observations[:horizon]:
        if not p or p<=0: continue
        if e1 is None and p<=signal["stop_loss"]:
            expired=d; status="بدون معامله؛ عبور از حد ضرر پیش از ورود"; done=True; break
        if units>0 and p<=signal["stop_loss"]:
            cash += units*signal["stop_loss"]; units=0
            stop=d; status="حد ضرر فعال شد"; done=True; break
        if e1 is None and p<=signal["entry1"]:
            q=5.0/signal["entry1"]; units+=q; total_bought+=q; cash-=5.0; e1=d
            status="ورود اول فعال شد"
        if e1 is not None and e2 is None and t1 is None and p<=signal["entry2"] and p>signal["stop_loss"]:
            q=5.0/signal["entry2"]; units+=q; total_bought+=q; cash-=5.0; e2=d
            status="هر دو ورود فعال شدند"
        if units>0 and t1 is None and p>=signal["target1"]:
            q=min(units,total_bought*0.5); cash+=q*signal["target1"]; units-=q; t1=d
            status="فروش اول فعال شد"
        if units>0 and t1 is not None and p>=signal["target2"]:
            cash+=units*signal["target2"]; units=0; t2=d
            status="فروش دوم فعال شد"; done=True; break
    if not done and units>0:
        status="فروش اول انجام شده؛ باقی‌مانده باز و ارزش‌گذاری روزانه" if t1 else ("هر دو ورود فعال؛ معامله باز و ارزش‌گذاری روزانه" if e2 else "ورود اول فعال؛ معامله باز و ارزش‌گذاری روزانه")
    elif not done and e1 is None:
        status="در انتظار ورود؛ هیچ نقطه ورودی فعال نشده"
    last=observations[min(horizon,len(observations))-1][1] if observations[:horizon] else None
    pnl=(cash+units*last-10.0) if last else None
    return {"entry1_date":e1,"entry2_date":e2,"stop_date":stop,"target1_date":t1,"target2_date":t2,"expired_date":expired,"status":status,"pnl_units":round(pnl,5) if pnl is not None else None,"return_pct":round(pnl/10*100,5) if pnl is not None else None}

def main():
    Path("output").mkdir(exist_ok=True)
    listing=get_listing()
    coverage=[]; signals=[]
    for name,fid in FUNDS:
        print("START "+name,flush=True)
        row={"fund":name,"bourseeye_id":fid,"paired":0,"signals":0,"status":""}
        try:
            raw=history(fid,listing)
            bars=[(d,v["close"],v["nav"]) for d,v in sorted(raw.items())]
            row.update(paired=len(bars),status="OK")
            for i in range(59,len(bars)-1):
                win=bars[i-59:i+1]
                premiums=[(b[1]/b[2]-1)*100 for b in win]
                percentile=sum(x<=premiums[-1] for x in premiums)/60*100
                if percentile>25 or i<15 or (bars[i][2]/bars[i-15][2]-1)*100<0 or i<5: continue
                today,yday,prev=bars[i],bars[i-1],bars[i-2]
                corr_ref=max(b[1] for b in bars[i-5:i-2])
                today_ref=max(b[1] for b in bars[i-3:i])
                if not (yday[1]<=corr_ref*.985 and today[1]<=today_ref*.985 and today[1]>yday[1] and yday[1]<prev[1]): continue
                closes_newest=[b[1] for b in reversed(bars[max(0,i-59):i+1])]
                lv=levels(closes_newest)
                if not lv: continue
                e1,e2,sl,t1,t2=lv
                future=bars[i+1:i+11]
                sig={"entry1":e1,"entry2":e2,"stop_loss":sl,"target1":t1,"target2":t2}
                sims={h:simulate_levels(sig,[(x[0],x[1]) for x in future],h) for h in (1,3,5,10)}
                horizons={}
                for h in (1,3,5,10):
                    f=bars[i+1:i+1+h]
                    horizons[f"{h}d_close_return_pct"]=round((f[-1][1]/today[1]-1)*100,4) if len(f)==h else None
                    horizons[f"{h}d_simulation"]=sims[h]
                signals.append({"fund":name,"signal_date":today[0],"signal_close":today[1],
                    "bubble_percentile":round(percentile,2),"nav_return_15d_pct":round((today[2]/bars[i-15][2]-1)*100,3),
                    "entry1":round(e1,2),"entry2":round(e2,2),"stop_loss":round(sl,2),
                    "target1":round(t1,2),"target2":round(t2,2),**horizons})
                row["signals"]+=1
        except Exception as e:
            row["status"]="ERROR: "+str(e)[:200]
        coverage.append(row)
        print(f'{name}: {row["status"]}; paired={row["paired"]}; signals={row["signals"]}',flush=True)
    with open("output/coverage.csv","w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=sorted({k for x in coverage for k in x}));w.writeheader();w.writerows(coverage)
    with open("output/signals.csv","w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=sorted({k for x in signals for k in x}) if signals else ["fund","signal_date"]);w.writeheader();w.writerows(signals)
    summary={"funds":len(FUNDS),"funds_with_data":sum(x["status"]=="OK" for x in coverage),
      "paired_fund_count_ge_60":sum(x["paired"]>=60 for x in coverage),"reconstructed_signals":len(signals),
      "price_source":"Bourseeye history table (closing price and NAV)",
      "warning":"Historical signals are reconstructed, not archived alerts. Forward execution uses daily closing prices only; intraday high/low sequence is unavailable in this source."}
    Path("output/summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
