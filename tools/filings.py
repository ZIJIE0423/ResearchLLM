import json,os
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urlencode

def datasink(path,**params):
    key=os.getenv("DATASINK_API_KEY")
    if not key: raise ValueError("DATASINK_API_KEY not configured")
    try:
        with urlopen("https://api.datasink.ing/"+path+"?"+urlencode(dict(params,apikey=key)),timeout=25) as r:
            return json.load(r)
    except Exception as e:
        raise RuntimeError(f"DataSinking request failed: {type(e).__name__}") from None

def local_records(root,ticker,as_of):
    path=Path(root)/f"{ticker}.json"
    if not path.exists(): return []
    records=json.loads(path.read_text(encoding="utf-8"))
    return [r for r in records if r.get("ticker")==ticker and r.get("published_at") and r["published_at"]<=as_of and r.get("url")]

def search(records,query):
    words=query.lower().split()
    return sorted(records,key=lambda r:sum(w in r.get("text","").lower() for w in words),reverse=True)[:4]
