from datetime import date,timedelta

def price_history(symbol,as_of):
    import yfinance as yf
    end=date.fromisoformat(as_of)
    start=end-timedelta(days=365)
    df=yf.Ticker(symbol).history(start=str(start),end=str(end+timedelta(days=1)),auto_adjust=False)
    if df.empty: raise ValueError("No price history returned")
    df=df.dropna(subset=["Adj Close","Close"])
    if df.empty: raise ValueError("No usable adjusted close")
    return {"url":f"https://finance.yahoo.com/quote/{symbol}/history/","start":str(df.index[0].date()),"end":str(df.index[-1].date()),
            "adjusted_close":[float(x) for x in df["Adj Close"]],"close":float(df["Close"].iloc[-1]),"dates":[str(x.date()) for x in df.index]}

def financials(symbol,as_of):
    # Yahoo statements lack reliable publication dates; keep them out of strict as-of numeric analysis.
    # A verified dated snapshot imported from official disclosures is the supported financial path.
    raise ValueError("Import a dated financial snapshot with verified publication date; Yahoo statements alone do not establish as-of availability")

def download_chart_cache(symbol,as_of,root):
    """Dependency-free Yahoo chart fallback; preserve vendor OHLCV and metadata."""
    from urllib.request import Request,urlopen
    from urllib.parse import urlencode,quote
    from datetime import datetime,timezone
    from zoneinfo import ZoneInfo
    import json,csv,hashlib,math
    end=date.fromisoformat(as_of)
    start=end-timedelta(days=365*3)
    params=urlencode({"period1":int(datetime.combine(start,datetime.min.time(),timezone.utc).timestamp()),"period2":int(datetime.combine(end+timedelta(days=2),datetime.min.time(),timezone.utc).timestamp()),"interval":"1d"})
    url=f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol,safe='')}?{params}"
    with urlopen(Request(url,headers={"User-Agent":"Mozilla/5.0"}),timeout=25) as response:
        data=json.load(response)["chart"]["result"][0]
    zone=ZoneInfo(data["meta"]["exchangeTimezoneName"])
    q=data["indicators"]["quote"][0];a=data["indicators"]["adjclose"][0]["adjclose"]
    rows=[]
    for i,ts in enumerate(data["timestamp"]):
        dt=datetime.fromtimestamp(ts,zone).date().isoformat()
        vals=[q[k][i] for k in ("open","high","low","close")]+[a[i],q["volume"][i]]
        if str(start)<=dt<=as_of and all(isinstance(v,(float,int)) and math.isfinite(v) for v in vals) and vals[3]>0 and vals[4]>0:rows.append([dt,*vals])
    if len(rows)<3:raise ValueError("Too few online Yahoo rows")
    path=root/symbol/"prices_1d.csv";path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(".tmp")
    with tmp.open("w",newline="",encoding="utf-8") as f:
        writer=csv.writer(f);writer.writerow(["Date","Open","High","Low","Close","Adj Close","Volume"]);writer.writerows(rows)
    tmp.replace(path)
    meta={"ticker":symbol,"source":"Yahoo Finance chart endpoint","source_url":f"https://finance.yahoo.com/quote/{symbol}/history","retrieved_at":datetime.now(timezone.utc).isoformat(),"first_date":rows[0][0],"last_date":rows[-1][0],"rows":len(rows),"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),"note":"Yahoo chart fallback; market-local dates; vendor adjusted close"}
    path.with_suffix(".meta.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
    return meta
