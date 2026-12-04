"""Fetch a bounded, date-labelled registry of official IR links.
This is a targeted source list, not exhaustive news discovery.
"""
import json,hashlib
from pathlib import Path
from urllib.request import Request,urlopen
from datetime import datetime,timezone
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
ALLOWED={"investor.nvidia.com","www.microsoft.com","news.microsoft.com"}
def collect(ticker,as_of,source_config=None):
    from lxml import html
    rows=json.loads((ROOT/"config/official_sources.json").read_text()).get(ticker,[])
    custom=(source_config or {}).get("custom_urls",[])
    rows=rows+[r for r in custom if r.get("ticker",ticker)==ticker and r.get("url") not in {x["url"] for x in rows}]
    saved=[];failures=[]
    base=ROOT/"data/live_cache"/ticker/"official"
    base.mkdir(parents=True,exist_ok=True)
    for i,row in enumerate(rows):
        if row["published_at"]>as_of:continue
        url=row["url"]
        try:
            assert urlsplit(url).hostname in ALLOWED
            with urlopen(Request(url,headers={"User-Agent":"Mozilla/5.0"}),timeout=18) as r:
                if urlsplit(r.geturl()).hostname not in ALLOWED:raise ValueError("Unexpected redirect")
                raw=r.read(5_000_000)
            doc=html.fromstring(raw)
            for elm in doc.xpath("//script|//style|//nav|//footer|//header"):elm.drop_tree()
            text="\n".join(line.strip() for line in doc.text_content().splitlines() if line.strip())
            if len(text)<300:raise ValueError("Empty or blocked document")
            rec={**row,"ticker":ticker,"source":"Official company investor relations","document_type":"official_announcement","retrieved_at":datetime.now(timezone.utc).isoformat(),"text":text,"sha256":hashlib.sha256(text.encode()).hexdigest(),"data_mode":"online primary source"}
            path=base/f"{i}.json";path.write_text(json.dumps(rec,ensure_ascii=False),encoding="utf-8")
            saved.append({"title":row["title"],"published_at":row["published_at"],"url":url})
        except Exception as e:failures.append({"title":row["title"],"error":type(e).__name__+(": HTTP "+str(e.code) if hasattr(e,"code") else "")})
    return {"documents":saved,"failures":failures,"coverage":"Targeted official announcements only, not exhaustive disclosure coverage"}
def records(ticker,as_of):
    out=[]
    for p in sorted((ROOT/"data/live_cache"/ticker/"official").glob("*.json")):
        r=json.loads(p.read_text(encoding="utf-8"))
        if r["ticker"]==ticker and r["published_at"]<=as_of and hashlib.sha256(r["text"].encode()).hexdigest()==r["sha256"]:out.append(r)
    return out
