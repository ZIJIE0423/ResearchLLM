import json,time
from pathlib import Path
from datetime import date,timedelta
from . import financial_metrics,risk_metrics,market_data,filings,snapshot,official

ROOT=Path(__file__).resolve().parents[1]
COMPANIES=json.loads((ROOT/"config/companies.json").read_text())
class Toolbox:
    def __init__(self,ticker,as_of,demo=False,snapshot_only=False,on_event=None,research_config=None):
        self.ticker=ticker
        self.as_of=as_of
        self.demo=demo
        self.snapshot_only=snapshot_only
        self.on_event=on_event
        self.research_config=research_config or {}
        self.filings_root=Path(self.research_config.get("filings_root",ROOT/"data/filings")).resolve()
        self.current_stage="research_planning"
        self.refresh_attempts=set()
        self.sources={}
        self.metrics={}
        self.trace=[]
        self.company=dict(zip(("name","provider","market","currency"),COMPANIES[ticker]))
        self.records=filings.local_records(self.filings_root,ticker,as_of) if not demo else [{"ticker":ticker,"published_at":as_of,"url":"fixture://synthetic","title":"SYNTHETIC TEST FIXTURE","text":"Hypothetical business faces demand uncertainty. Not real company information.","financials":{"revenue":100,"previous_revenue":80,"gross_profit":50,"net_income":20,"ocf":30,"capex":-10,"ttm_eps":4,"price":120,"common_equity":100,"shares":10,"debt":20,"equity":100,"current_assets":60,"current_liabilities":30},"currency":self.company["currency"],"period_end":as_of,"period_type":"annual"}]
        if not demo:self.records=self.documents_for(ticker)
    def emit(self,event):
        if self.on_event:self.on_event({"stage":self.current_stage,**event})
    def _sources(self):
        value=self.research_config.get("data_sources",{})
        if isinstance(value,list):value={x.get("id"):x for x in value}
        return value if isinstance(value,dict) else {}
    def source_config(self,name):
        return self._sources().get(name,{})
    def source_enabled(self,name):
        return self.source_config(name).get("enabled",True) is not False
    def cache_allowed(self,name):
        return self.snapshot_only or self.source_config(name).get("cache_fallback",True) is not False
    def documents_for(self,ticker,include_uploads=True):
        """Load only enabled sources, applying cutoff, document window and cache policy."""
        records=[];seen=set()
        if include_uploads and self.source_enabled("uploads"):
            records.extend(filings.local_records(self.filings_root,ticker,self.as_of))
        for source in ("sec_edgar","transcripts"):
            roots=[snapshot.SNAP] if self.snapshot_only else [snapshot.LIVE]+([snapshot.SNAP] if self.cache_allowed(source) else [])
            for root in roots:
                for record in snapshot.documents(ticker,self.as_of,root):
                    record_source="transcripts" if record.get("document_type")=="transcript" else "sec_edgar"
                    if source==record_source and self.source_enabled(source) and record.get("url") not in seen:
                        records.append(record);seen.add(record.get("url"))
        if not self.snapshot_only and self.source_enabled("corporate_ir") and self.cache_allowed("corporate_ir"):
            for record in official.records(ticker,self.as_of):
                if record.get("url") not in seen:records.append(record);seen.add(record.get("url"))
        days=self.research_config.get("document_window_days")
        if days:
            start=(date.fromisoformat(self.as_of)-timedelta(days=int(days))).isoformat()
            records=[r for r in records if not r.get("published_at") or r["published_at"]>=start]
        return records
    def get_dataset_status(self):
        if self.demo:return {"mode":"synthetic demo"}
        try:
            prices=self._prices()
            price_date=prices["dates"][-1]
        except (ValueError,FileNotFoundError):price_date=None
        return {"mode":"snapshot only" if self.snapshot_only else "cache + online tools","price_last_date":price_date,"research_as_of":self.as_of,"document_count":len(self.records),"latest_document_date":max((r.get("published_at","") for r in self.records),default=None),"official_documents":[{"title":r["title"],"published_at":r["published_at"]} for r in self.records if r.get("document_type")=="official_announcement"],"archived_direct_facts":len(snapshot.facts(self.ticker,self.as_of)) if self.source_enabled("sec_edgar") else 0,"warning":"Archived data may be stale; source claims not independently reverified. Use refresh_data for gaps if permitted."}
    def refresh_data(self,category):
        if self.demo or self.snapshot_only:return {"error":"Online collection disabled for this run"}
        if category not in ("prices","financials","filings","transcripts","news","seekingalpha","estimates","official"):return {"error":"Invalid category"}
        source={"prices":"yahoo_finance","financials":"sec_edgar","filings":"sec_edgar","transcripts":"transcripts","news":"yahoo_finance","seekingalpha":"seeking_alpha","estimates":"yahoo_finance","official":"corporate_ir"}[category]
        if not self.source_enabled(source):return {"error":"Source disabled by research configuration","source":source}
        if category in self.refresh_attempts:return {"error":"Already attempted this category"}
        self.refresh_attempts.add(category)
        result=official.collect(self.ticker,self.as_of,self.source_config("corporate_ir")) if category=="official" else snapshot.refresh(self.ticker,category,self.as_of)
        if category=="official":
            known={r.get("url") for r in self.records}
            available=official.records(self.ticker,self.as_of)
            if not self.cache_allowed("corporate_ir"):
                saved_urls={item["url"] for item in result.get("documents",[])}
                available=[r for r in available if r["url"] in saved_urls]
            self.records.extend(r for r in available if r["url"] not in known)
            if result.get("failures") and not result.get("documents"):
                result={"error":"All configured official source requests failed",**result}
            elif result.get("failures"):
                result={"status":"partial",**result}
        if category in ("filings","transcripts"):
            records=snapshot.documents(self.ticker,self.as_of,snapshot.LIVE)
            known={r.get("url") for r in self.records}
            self.records.extend(r for r in records if r.get("url") not in known)
        if category=="prices" and hasattr(self,"price_id"):del self.price_id
        if category=="prices":self.metrics={k:v for k,v in self.metrics.items() if not k.startswith("risk.")}
        if category=="financials" and hasattr(self,"financial_id"):del self.financial_id
        if category=="financials":self.metrics={k:v for k,v in self.metrics.items() if not k.startswith("financial.")}
        return {"status":"collected; date/coverage still checked on retrieval",**result}
    def get_financial_facts(self,metric):
        if self.demo:return []
        if not self.source_enabled("sec_edgar"):raise ValueError("SEC EDGAR source disabled")
        records=snapshot.facts(self.ticker,self.as_of)
        allowed={"revenue","revenue_q","net_income","net_income_q","gross_profit","cfo","cfo_q","capex","eps_diluted","operating_income","assets","equity"}
        if metric not in allowed:raise ValueError("Unsupported metric")
        selected=sorted([v for k,v in records.items() if k.split(".")[1]==metric],key=lambda v:v["period_end"])[-8:]
        out=[]
        for f in selected:
            sid=self.add("financial_fact",{"url":f["source_url"],"title":f["key"],"published_at":f["filed"],**f})
            out.append({"source_id":sid,"value":f["value"],"unit":f["unit"],"period_start":f["period_start"],"period_end":f["period_end"],"filed":f["filed"]})
        return out
    def get_market_context(self,category):
        if self.demo:return []
        if category not in ("news","seekingalpha","estimates"):raise ValueError("Invalid context category")
        source="seeking_alpha" if category=="seekingalpha" else "yahoo_finance"
        if not self.source_enabled(source):return {"error":"Source disabled by research configuration","source":source}
        data=None if self.snapshot_only else snapshot.metadata(self.ticker,self.as_of,category,snapshot.LIVE)
        if not data and self.cache_allowed(source):data=snapshot.metadata(self.ticker,self.as_of,category)
        if data and self.research_config.get("document_window_days") and "items" in data:
            start=(date.fromisoformat(self.as_of)-timedelta(days=int(self.research_config["document_window_days"]))).isoformat()
            data["items"]=[x for x in data["items"] if str(x.get("published",""))[:10]>=start]
        if not data:return {"error":"No dated context available; refresh if appropriate"}
        sid=self.add(category,{"url":data["source_url"],"title":category,"published_at":data["retrieved_at"][:10],"data":data})
        return {"source_id":sid,"data":data,"warning":"Third-party estimates or metadata, not verified company disclosures; headlines are not article bodies."}
    def add(self,key,data):
        sid=f"S{len(self.sources)+1:03}"
        self.sources[sid]={"ticker":self.ticker,"as_of":self.as_of,"kind":key,"synthetic":self.demo,**data}
        return sid
    def resolve_company(self):
        return {"ticker":self.ticker,**self.company}
    def list_financial_reports(self):
        # Only local verified records can become sources. Remote metadata is for discovery.
        local=[{"index":i,**{k:v for k,v in r.items() if k not in ("text","financials")}} for i,r in enumerate(self.records)]
        return {"local":local}
    def discover_remote_reports(self):
        if self.demo or self.snapshot_only: return {"status":"Online discovery disabled"}
        if not self.source_enabled("datasinking"):return {"error":"DataSinking source disabled"}
        return {"unverified_metadata":filings.datasink("documents",symbol=self.company["provider"],size=3),"warning":"Verify issuer, publication dates and document IDs before importing."}
    def read_official_announcements(self):
        output=[]
        for r in self.records:
            if r.get("document_type")=="official_announcement":
                # Focus on announcement body, not header boilerplate.
                text=r["text"]; start=text.lower().find("globe newswire")
                if start<0:start=text.lower().find("redmond")
                if start<0:start=0
                chunk=text[max(0,start-140):max(0,start-140)+6500]
                sid=self.add("official",{**{k:v for k,v in r.items() if k!="text"},"text":chunk,"offset":max(0,start-140)})
                output.append({"source_id":sid,"title":r["title"],"published_at":r["published_at"],"text":chunk})
        return output
    def get_financial_report(self,index):
        if type(index) is not int or not 0<=index<len(self.records): raise ValueError("Invalid report index")
        r=self.records[index]
        sid=self.add("filing",{**{k:v for k,v in r.items() if k not in ("financials","text")},"text":r.get("text","")[:6000],"offset":0})
        return {"source_id":sid,"title":r.get("title"),"text":r.get("text","")[:6000]}
    def search_local_evidence(self,query):
        results=[]
        for r,offset,chunk in snapshot.snippets(self.records,query):
            sid=self.add("filing",{**{k:v for k,v in r.items() if k not in ("text","financials")},"text":chunk,"offset":offset})
            results.append({"source_id":sid,"title":r.get("title"),"published_at":r.get("published_at"),"text":chunk,"offset":offset})
        return results
    def load_prices(self,ticker=None):
        ticker=ticker or self.ticker
        if not self.source_enabled("yahoo_finance"):raise ValueError("Yahoo Finance source disabled")
        days=int(self.research_config.get("history_days",365))
        roots=[snapshot.SNAP] if self.snapshot_only else [snapshot.LIVE]+([snapshot.SNAP] if self.cache_allowed("yahoo_finance") else [])
        for root in roots:
            try:return snapshot.prices(ticker,self.as_of,root,window_days=days)
            except FileNotFoundError:pass
        if self.snapshot_only:raise ValueError("No cached prices available")
        market_data.download_chart_cache(ticker,self.as_of,snapshot.LIVE)
        return snapshot.prices(ticker,self.as_of,snapshot.LIVE,window_days=days)
    def _prices(self):
        return self.load_prices(self.ticker)
    def get_price_history(self):
        if hasattr(self,"price_id"): return {"source_id":self.price_id,**self.sources[self.price_id]["summary"]}
        data=({"url":"fixture://synthetic","adjusted_close":[100,105,98,108,120],"dates":[str(date.fromisoformat(self.as_of)-timedelta(days=i)) for i in range(4,-1,-1)],"close":120} if self.demo else self._prices())
        summary={"observations":len(data["adjusted_close"]),"close":data["close"],"currency":self.company["currency"],"first_date":data["dates"][0],"last_date":data["dates"][-1],"data_mode":data.get("data_mode","synthetic" if self.demo else "online"),"coverage_note":data.get("coverage_note","")}
        self.price_id=self.add("prices",{**data,"summary":summary})
        return {"source_id":self.price_id,**summary}
    def get_financials(self):
        if hasattr(self,"financial_id"): return {"source_id":self.financial_id,"period_end":self.sources[self.financial_id]["period_end"],"period_type":self.sources[self.financial_id]["period_type"],**self.sources[self.financial_id]["financials"]}
        eligible=[r for r in self.records if r.get("financials") and r.get("currency")==self.company["currency"] and r.get("period_end") and r["period_end"]<=self.as_of and r.get("period_type")]
        if not self.demo and self.source_enabled("sec_edgar"):
            if self.cache_allowed("sec_edgar"):
                try:eligible.append(snapshot.financial_snapshot(self.ticker,self.as_of))
                except ValueError:pass
            live=None if self.snapshot_only else snapshot.live_financial_snapshot(self.ticker,self.as_of)
            if live:eligible.append(live)
        if not eligible: raise ValueError("No dated financial snapshot; try refresh_data financials")
        r=max(eligible,key=lambda r:(r["period_end"],r.get("published_at","")))
        self.financial_id=self.add("financials",r)
        return {"source_id":self.financial_id,"period_end":r["period_end"],"period_type":r["period_type"],**r["financials"]}
    def save_metrics(self,kind,values,ids):
        for name,value in values.items():
            self.metrics[kind+"."+name]={"value":value,"unit": ("ratio" if name in {"revenue_growth","gross_margin","net_margin","debt_equity","current_ratio","total_return","annual_volatility","max_drawdown","var95","cvar95","sharpe","pe","pb"} else (self.company["currency"]+"/share" if name in ("eps","close") else self.company["currency"])),"notes": "Unavailable or incompatible input" if value is None else ("Daily adjusted closes; 252 annualization; empirical worst ceil(5%) tail" if kind=="risk" else "Dated source snapshot; not independently reverified; CAPEX normalized positive"),"input_source_ids":ids,"status":"missing" if value is None else "available"}
        return {k:v for k,v in self.metrics.items() if k.startswith(kind+".")}
    def calculate_financial_ratios(self):
        f=self.get_financials(); f.pop("source_id")
        ids=[self.financial_id]
        # Real P/E and P/B disabled unless a separately verified compatible price snapshot is supplied.
        if not self.demo: f["price"]=None
        return self.save_metrics("financial",financial_metrics.calculate(f),ids)
    def calculate_risk_metrics(self):
        self.get_price_history()
        return self.save_metrics("risk",{**risk_metrics.calculate(self.sources[self.price_id]["adjusted_close"]),"close":self.sources[self.price_id]["close"]},[self.price_id])
    def registry(self):
        return {name:getattr(self,name) for name in ("resolve_company","get_dataset_status","refresh_data","read_official_announcements","get_financial_facts","get_market_context","list_financial_reports","discover_remote_reports","get_financial_report","search_local_evidence","get_price_history","get_financials","calculate_financial_ratios","calculate_risk_metrics")}
    def call(self,name,args):
        started=time.monotonic();before=set(self.sources)
        self.emit({"type":"tool.started","status":"running","tool":name,"message":"Tool started: "+name,"details":{"arguments":args}})
        try:
            if not isinstance(args,dict):raise ValueError("Invalid arguments")
            if name not in self.registry(): raise ValueError("Unknown tool")
            result=self.registry()[name](**args)
        except Exception as e:
            result={"error":type(e).__name__,"message":str(e) if isinstance(e,ValueError) else ("Missing dependency: "+str(e) if isinstance(e,ModuleNotFoundError) else "Tool unavailable; inspect local configuration or network")}
        trace={"tool":name,"arguments":args,"result":result,"elapsed_seconds":round(time.monotonic()-started,3)}
        self.trace.append(trace)
        encoded=json.dumps(result,ensure_ascii=False,default=str)
        details={"arguments":args,"result":result if len(encoded)<=30000 else {"truncated":True,"preview":encoded[:30000]}}
        outcome="failed" if isinstance(result,dict) and "error" in result else "partial" if isinstance(result,dict) and result.get("status")=="partial" else "completed"
        self.emit({"type":"tool.finished","status":outcome,"tool":name,"message":("Tool failed: " if outcome=="failed" else "Tool partially completed: " if outcome=="partial" else "Tool completed: ")+name,"duration_seconds":trace["elapsed_seconds"],"source_ids":[s for s in self.sources if s not in before],"details":details})
        return result
    def schemas(self):
        schemas=[]
        for name in self.registry():
            props={"index":{"type":"integer","minimum":0}} if name=="get_financial_report" else {"query":{"type":"string"}} if name=="search_local_evidence" else {"category":{"type":"string","enum":["prices","financials","filings","transcripts","news","seekingalpha","estimates","official"]}} if name=="refresh_data" else {"category":{"type":"string","enum":["news","seekingalpha","estimates"]}} if name=="get_market_context" else {"metric":{"type":"string","enum":["revenue","revenue_q","net_income","net_income_q","gross_profit","cfo","cfo_q","capex","eps_diluted","operating_income","assets","equity"]}} if name=="get_financial_facts" else {}
            schemas.append({"type":"function","function":{"name":name,"description":name.replace("_"," ")+" for the current company and as-of date","parameters":{"type":"object","properties":props,"required":list(props),"additionalProperties":False}}})
        return schemas
