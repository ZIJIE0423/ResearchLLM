"""Read user-provided archived data and collect via original source adapters.
The original snapshot remains immutable. Online updates are kept separately.
"""
import csv,json,hashlib,math
from pathlib import Path
from datetime import date,timedelta
ROOT=Path(__file__).resolve().parents[1]
SNAP=ROOT/"data/snapshot"
LIVE=ROOT/"data/live_cache"
def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))
def iso(v):
    return str(v or "")[:10]
def digest(path,meta):
    return hashlib.sha256(path.read_bytes()).hexdigest()==meta.get("sha256")
def available(date_str,as_of):
    try: return date.fromisoformat(iso(date_str))<=date.fromisoformat(as_of)
    except ValueError: return False
def prices(ticker,as_of,root=SNAP,window_days=365):
    path=root/ticker/"prices_1d.csv"
    meta=read(path.with_suffix(".meta.json"))
    if not digest(path,meta): raise ValueError("Price file checksum mismatch")
    start=(date.fromisoformat(as_of)-timedelta(days=int(window_days))).isoformat()
    with path.open(encoding="utf-8-sig",newline="") as f:
        rows=[r for r in csv.DictReader(f) if start<=iso(r["Date"])<=as_of]
    rows.sort(key=lambda r:r["Date"])
    if len(rows)<3: raise ValueError("Too few cached price observations")
    if len({iso(r["Date"]) for r in rows})!=len(rows): raise ValueError("Duplicate date")
    adj=[float(r["Adj Close"]) for r in rows]
    if any(not math.isfinite(x) or x<=0 for x in adj):raise ValueError("Invalid adjusted price")
    return {"url":meta["source_url"],"retrieved_at":meta["retrieved_at"],"adjusted_close":adj,"dates":[iso(r["Date"]) for r in rows],"close":float(rows[-1]["Close"]),"volume":int(float(rows[-1]["Volume"])),"sha256":meta["sha256"],"data_mode":"archived snapshot" if root==SNAP else "online cache","coverage_note":"Latest observation may precede requested cutoff; adjusted prices reflect vendor snapshot."}
def facts(ticker,as_of):
    p=SNAP/ticker/"registry.json"
    if not p.exists():return {}
    reg=read(p)
    # Only dated direct SEC facts; don't trust derived metrics from old code.
    return {k:v for k,v in reg.items() if k.startswith(ticker+".") and v.get("form") in ("10-K","10-Q") and not v.get("inputs") and v.get("source_url") and available(v.get("filed"),as_of) and available(v.get("period_end"),as_of) and isinstance(v.get("value"),(int,float)) and math.isfinite(v["value"])}
def financial_snapshot(ticker,as_of):
    reg=facts(ticker,as_of)
    revenue=sorted([v for k,v in reg.items() if k.split(".")[1]=="revenue"],key=lambda v:v["period_end"])
    if not revenue:raise ValueError("No eligible annual revenue in archive")
    latest=revenue[-1]; end=latest["period_end"]; start=latest["period_start"]
    mapping={"revenue":"revenue","gross_profit":"gross_profit","net_income":"net_income","eps":"eps_diluted","ocf":"cfo","capex":"capex","equity":"equity"}
    selected={}; values={}
    for name,metric in mapping.items():
        item=reg.get(f"{ticker}.{metric}.{end}")
        if item and (name=="equity" or item.get("period_start")==start):
            selected[name]=item;values[name]=item["value"]
    if len(revenue)>1 and 330< (date.fromisoformat(end)-date.fromisoformat(revenue[-2]["period_end"])).days<400:
        selected["previous_revenue"]=revenue[-2];values["previous_revenue"]=revenue[-2]["value"]
    return {"ticker":ticker,"title":"Archived SEC XBRL annual financial snapshot","url":latest["source_url"],"published_at":max(v["filed"] for v in selected.values()),"period_end":end,"period_start":start,"period_type":"annual","currency":"USD","financials":values,"fact_records":selected,"data_mode":"archived snapshot; external source not independently reverified"}
def documents(ticker,as_of,root=SNAP):
    base=root/ticker; output=[]
    subs=base/"submissions.json"
    if subs.exists():
        rec=read(subs)["filings"]["recent"]
        lookup=dict(zip(rec["accessionNumber"],zip(rec["filingDate"],rec["reportDate"])))
        for mp in sorted((base/"filings").glob("*.meta.json")):
            m=read(mp);file=mp.with_name(mp.name.replace(".meta.json",".txt"))
            pub,period=lookup.get(m.get("accession"),("",""))
            if not file.exists() or not available(pub,as_of) or m.get("ticker")!=ticker:continue
            # Windows newline normalization in upstream package.
            txt=file.read_text(encoding="utf-8-sig")
            if not (digest(file,m) or hashlib.sha256(txt.encode()).hexdigest()==m.get("sha256")):continue
            output.append({"ticker":ticker,"title":mp.name.replace(".meta.json",""),"url":m["source_url"],"published_at":pub,"period_end":period,"text":txt,"source":m["source"],"document_type":m["form"],"retrieved_at":m["retrieved_at"],"sha256":m["sha256"]})
    for mp in sorted((base/"transcripts").glob("*.meta.json")):
        m=read(mp);file=mp.with_name(mp.name.replace(".meta.json",".txt"))
        if not file.exists() or not available(m.get("call_date"),as_of) or m.get("ticker")!=ticker:continue
        txt=file.read_text(encoding="utf-8-sig")
        if not (digest(file,m) or hashlib.sha256(txt.encode()).hexdigest()==m.get("sha256")):continue
        output.append({"ticker":ticker,"title":m["period"]+" earnings call transcript","url":m["source_url"],"published_at":m["call_date"],"text":txt,"source":m["source"],"document_type":"transcript","retrieved_at":m["retrieved_at"],"sha256":m["sha256"]})
    return output
def snippets(records,query):
    import re
    words=set(re.findall(r"[a-zA-Z0-9]{3,}",query.lower()))
    chunks=[]
    for r in records:
        text=r.get("text","")
        for start in range(0,len(text),1800):
            chunk=text[start:start+2100]
            score=sum(chunk.lower().count(w) for w in words)
            if score:chunks.append((score,start,r,chunk))
    chunks.sort(key=lambda x:x[0],reverse=True)
    return [(r,start,chunk) for _,start,r,chunk in chunks[:4]]
def metadata(ticker,as_of,kind,root=SNAP):
    file={"news":"news.json","seekingalpha":"seekingalpha.json","estimates":"yahoo_estimates.json"}[kind]
    p=root/ticker/file
    if not p.exists():return None
    data=read(p)
    if data.get("ticker")!=ticker or not available(data.get("retrieved_at"),as_of):return None
    if "items" in data: data["items"]=[x for x in data["items"] if available(x.get("published"),as_of)][:10]
    return data
def refresh(ticker,kind,as_of):
    """Run original collectors for one permitted ticker; never overwrite snapshot."""
    if kind=="prices":
        try:
            from collectors.prices import download_prices
        except ModuleNotFoundError:
            from .market_data import download_chart_cache
            meta=download_chart_cache(ticker,as_of,LIVE)
            return {"file":"prices_1d.csv","rows":meta["rows"],"last_date":meta["last_date"],"collector":"Yahoo chart fallback"}
        download_prices(ticker,force=True)
        return {"file":"prices_1d.csv","collector":"original yfinance collector"}
    if kind in ("financials","filings"):
        from collectors import sec
        if ticker not in sec.CIK: raise ValueError("SEC collection supports the three archived US tickers")
        if kind=="financials":
            sec.download_companyfacts(ticker,force=True)
            return {"file":"companyfacts.json"}
        sec.download_submissions(ticker,force=True)
        for form in ("10-K","10-Q","8-K"):
            options=[f for f in sec.latest_filings(ticker,form,40) if available(f["filing_date"],as_of)]
            if form=="8-K": options=[f for f in options if "2.02" in f["items"]]
            if options:
                f=options[0]
                if form=="8-K":sec.download_8k_exhibit(ticker,f["accession"],f["primary_doc"])
                else:sec.download_filing_text(ticker,f["accession"],f["primary_doc"],form)
        return {"documents":len(documents(ticker,as_of,LIVE))}
    if kind=="transcripts":
        from collectors import fetch_transcripts as c
        for item in c.list_quarters(ticker)[:2]:c.fetch_one(ticker,item)
        return {"documents":len(documents(ticker,as_of,LIVE))}
    if kind=="news":
        from collectors.fetch_news import fetch_news
        from collectors.provenance import now_hkt
        payload={"ticker":ticker,"source":"Yahoo Finance news","source_url":f"https://finance.yahoo.com/quote/{ticker}/news","retrieved_at":now_hkt(),"items":fetch_news(ticker)}
        file="news.json"
    elif kind=="seekingalpha":
        from collectors.fetch_seekingalpha import fetch
        from collectors.provenance import now_hkt
        payload={"ticker":ticker,"source":"Seeking Alpha public RSS metadata only","source_url":f"https://seekingalpha.com/symbol/{ticker}/feed.xml","retrieved_at":now_hkt(),"items":fetch(ticker)}
        file="seekingalpha.json"
    elif kind=="estimates":
        from collectors.fetch_estimates import fetch
        payload=fetch(ticker);file="yahoo_estimates.json"
    else:raise ValueError("Unsupported collection category")
    path=LIVE/ticker/file;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(payload,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    return {"file":file}
def live_financial_snapshot(ticker,as_of):
    path=LIVE/ticker/"companyfacts.json"
    if not path.exists():return None
    meta=read(path.with_suffix(".meta.json"))
    if not digest(path,meta):raise ValueError("SEC file checksum mismatch")
    gaap=read(path)["facts"]["us-gaap"]
    tags={"revenue":["RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet"],"gross_profit":["GrossProfit"],"net_income":["NetIncomeLoss"],"eps":["EarningsPerShareDiluted"],"ocf":["NetCashProvidedByUsedInOperatingActivities"],"capex":["PaymentsToAcquirePropertyPlantAndEquipment","PaymentsToAcquireProductiveAssets"],"equity":["StockholdersEquity"],"debt":["LongTermDebtAndFinanceLeaseLiabilityCurrent","LongTermDebtCurrent"],"current_assets":["AssetsCurrent"],"current_liabilities":["LiabilitiesCurrent"]}
    series={}
    for name,names in tags.items():
        if name=="debt":continue # don't confuse current debt with total interest-bearing debt
        out={}
        for tag in names:
            for it in gaap.get(tag,{}).get("units",{}).get("USD/shares" if name=="eps" else "USD",[]):
                if it.get("form")!="10-K" or not available(it.get("filed"),as_of) or not available(it.get("end"),as_of):continue
                if name in ("equity","current_assets","current_liabilities"):
                    if it.get("start"):continue
                else:
                    if not it.get("start") or not 350<=(date.fromisoformat(it["end"])-date.fromisoformat(it["start"])).days<=380:continue
                key=it["end"]
                if key not in out or it["filed"]>out[key]["filed"]:out[key]={**it,"tag":tag}
        series[name]=out
    if not series["revenue"]:return None
    end=max(series["revenue"]);start=series["revenue"][end]["start"]
    rec={k:v[end] for k,v in series.items() if end in v and (k in ("equity","current_assets","current_liabilities") or v[end].get("start")==start)}
    prev=sorted(series["revenue"])
    if len(prev)>1 and 330<(date.fromisoformat(end)-date.fromisoformat(prev[-2])).days<400:rec["previous_revenue"]=series["revenue"][prev[-2]]
    return {"ticker":ticker,"title":"SEC XBRL annual financial snapshot (online)","url":meta["source_url"],"published_at":max(r["filed"] for r in rec.values()),"period_end":end,"period_start":start,"period_type":"annual","currency":"USD","financials":{k:v["val"] for k,v in rec.items()},"fact_records":rec,"data_mode":"online","retrieved_at":meta["retrieved_at"]}
