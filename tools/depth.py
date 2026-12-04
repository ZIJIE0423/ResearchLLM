"""V4: point-in-time statement extraction, source-level lineage and deterministic metrics."""
import re,math,statistics,json
from datetime import date,timedelta
from . import snapshot,official,market_data
from pathlib import Path

def number(s):
    s=s.strip().replace(",","").replace("$","").replace(" ","")
    if s in ("-","—","–"):return 0.0
    neg=s.startswith("(");v=float(s.strip("()"));return -v if neg else v

def row(text,label,n,scale=1e6):
    # labels anchored to a bounded financial-statement region, not prose
    pattern=rf"{label}\s*(?:\$\s*)?((?:\(?\s*[-—–\d,.]+\s*\)?\s*\$?\s*){{{n}}})"
    # explicit row tokenization: whitespace or currency separates numeric cells
    token=re.compile(r"\s*\$?\s*(\(\s*\d[\d,]*(?:\.\d+)?\s*\)|\d[\d,]*(?:\.\d+)?|[-—–])")
    for m in re.finditer(label+r"(?=\s|\$)",text,re.I):
        if label.lower().startswith("long") and text[max(0,m.start()-19):m.start()].lower().endswith("current portion of "):continue
        rest=text[m.end():];vals=[];end=m.end()
        for _ in range(n):
            hit=token.match(rest)
            if not hit:break
            vals.append(number(hit.group(1))*scale);end+=hit.end();rest=rest[hit.end():]
        if len(vals)==n:return vals,text[m.start():end]
    raise ValueError("Missing/invalid statement row: "+label)

def parse_statements(rec,ticker):
    s=rec["text"]; flat=re.sub(r"[\u00a0\s]+"," ",s)
    if ticker=="NVDA":
        a=flat.lower().find("three months ended nine months ended")
        # first occurrence must be actual detailed statement, not summary
        a=flat.lower().find("three months ended nine months ended",flat.lower().find("condensed consolidated statements of income"))
        b=flat.lower().find("condensed consolidated balance sheets",a)
        c=flat.lower().find("condensed consolidated statements of cash flows",b)
        d=flat.lower().find("reconciliation of gaap",c)
        if min(a,b,c,d)<0:raise ValueError("NVDA official tables not found")
        income=flat[a:b];balance=flat[b:c];cash=flat[c:d];n=4
        inc={"revenue":"Revenue","gross_profit":"Gross profit","operating_income":"Operating income","net_income":"Net income","eps":"Diluted"}
        bal={"current_assets":"Total current assets","current_liabilities":"Total current liabilities","equity":"Shareholders' equity","assets":"Total assets","liabilities":"Total liabilities","cash":"Cash and cash equivalents","short_debt":"Short-term debt","long_debt":"Long-term debt","receivables":"Accounts receivable, net","inventory":"Inventories","short_investments":"Marketable debt securities"}
        cf={"ocf":"Net cash provided by operating activities","capex":"Purchases related to property and equipment and intangible assets","capital_principal":"Principal payments on property and equipment and intangible assets"}
    else:
        a=flat.lower().find("three months ended september 30, 2026 2025 revenue:")
        b=flat.lower().find("balance sheets (in millions)",a)
        # PDF-like line breaks: BAL ANCE SHEETS becomes BAL ANCE SHEETS
        if b<0:b=flat.lower().find("bal ance sheets (in millions)",a)
        c=flat.lower().find("cash flows statements (in millions)",b)
        if c<0:c=flat.lower().find("cash flows statements (in millions)",a)
        d=flat.lower().find("stockholders’ equity statements",c)
        if d<0:d=c+9000
        if min(a,b,c)<0:raise ValueError("MSFT SEC tables not found")
        income=flat[a:b];balance=flat[b:c];cash=flat[c:d];n=2
        inc={"revenue":"Total revenue","gross_profit":"Gross margin","operating_income":"Operating income","net_income":"Net income","eps":"Diluted"}
        bal={"current_assets":"Total current assets","current_liabilities":"Total current liabilities","equity":"Total stockholders’ equity","assets":"Total assets","liabilities":"Total liabilities","cash":"Cash and cash equivalents","short_debt":"Current portion of long-term debt","long_debt":"Long-term debt","inventory":"Inventories","short_investments":"Short-term investments"}
        cf={"ocf":"Net cash from operations","capex":"Additions to property and equipment"}
    result={}
    for group,labels,count in [(income,inc,n),(balance,bal,2),(cash,cf,n)]:
        for key,label in labels.items():
            try:
                vals,excerpt=row(group,re.escape(label),count,1 if key=="eps" else 1e6)
                if key in ("capex","capital_principal"): vals=[abs(x) for x in vals]
                result[key]={"values":vals,"excerpt":excerpt,"label":label}
            except ValueError:continue
    if ticker=="MSFT":
        m=re.search(r"; outstanding\s+([\d,]+)\s+and\s+([\d,]+)",balance,re.I)
        if m:result["shares"]={"values":[number(m.group(i))*1e6 for i in (1,2)],"excerpt":m.group(0),"label":"Period-end common shares outstanding"}
        # vendor receivables label spans allowance; explicit exact row following allowances
        m=re.search(r"Accounts receivable, net of allowance for doubtful accounts of\s+\$\s*[\d,]+\s+and\s+\$\s*[\d,]+\s+([\d,]+)\s+([\d,]+)",balance,re.I)
        if m:result["receivables"]={"values":[number(m.group(i))*1e6 for i in (1,2)],"excerpt":m.group(0),"label":"Accounts receivable, net"}
    if all(k in result for k in ("assets","liabilities","equity")):
        if abs(result["assets"]["values"][0]-result["liabilities"]["values"][0]-result["equity"]["values"][0])>2e6:raise ValueError("Balance sheet does not reconcile")
    if not all(k in result for k in ("revenue","gross_profit","net_income","operating_income","eps","current_assets","current_liabilities","equity","ocf","capex")):
        raise ValueError("Core rows absent: "+str(set(("revenue","gross_profit","net_income","operating_income","eps","current_assets","current_liabilities","equity","ocf","capex"))-result.keys()))
    return result

def annual_ledger(ticker,as_of,annual_years=3):
    reg=snapshot.facts(ticker,as_of)
    fiscal=sorted(v["period_end"] for k,v in reg.items() if k.split(".")[1]=="revenue")[-int(annual_years):]
    fields={"revenue":"revenue","gross_profit":"gross_profit","operating_income":"operating_income","net_income":"net_income","ocf":"cfo","capex":"capex","eps":"eps_diluted","equity":"equity","assets":"assets"}
    rows=[]
    for end in fiscal:
        base=reg[f"{ticker}.revenue.{end}"];items={}
        for k,tag in fields.items():
            rec=reg.get(f"{ticker}.{tag}.{end}")
            if rec and (k in ("equity","assets") or rec.get("period_start")==base.get("period_start")):
                items[k]=rec
        rows.append({"period_end":end,"facts":items})
    return rows

def compute(op,operands):
    if any(x is None for x in operands):return None
    if not all(math.isfinite(x) for x in operands):return None
    if op=="identity":return operands[0]
    if op=="sum":return sum(operands)
    if op=="subtract":return operands[0]-operands[1]
    if op=="ratio":return operands[0]/operands[1] if operands[1]>0 else None
    if op=="growth":return operands[0]/operands[1]-1 if operands[1]>0 else None
    if op=="ttm":return operands[0]+operands[1]-operands[2]
    if op=="average_balance_return":
        avg=(operands[1]+operands[2])/2
        return operands[0]/avg if avg>0 else None
    if op=="ttm_fcf":
        return (operands[0]+operands[1]-operands[2])-(operands[3]+operands[4]-operands[5])
    if op=="fcf_yield":
        base=operands[6]*operands[7]
        return ((operands[0]+operands[1]-operands[2])-(operands[3]+operands[4]-operands[5]))/base if base>0 else None
    if op=="fcf_growth":
        prev=operands[2]-operands[3]
        return (operands[0]-operands[1])/prev-1 if prev>0 else None
    if op=="margin_delta":
        return operands[0]/operands[1]-operands[2]/operands[3] if operands[1]>0 and operands[3]>0 else None
    if op=="price_book":return operands[0]*operands[1]/operands[2] if operands[2]>0 else None
    if op=="price_eps":return operands[0]/(operands[1]+operands[2]-operands[3]) if operands[1]+operands[2]-operands[3]>0 else None
    if op=="fcf_margin":return (operands[0]-operands[1])/operands[2] if operands[2]>0 else None
    if op=="debt_equity":return (operands[0]+operands[1])/operands[2] if operands[2]>0 else None
    raise ValueError("Unknown formula "+op)

class Ledger:
    def __init__(self,box):
        self.box=box;self.raw={};self.metrics={};self.tables={};self.warnings=[]
    def add(self,key,value,sid,unit,period,excerpt=None):
        self.raw[key]={"value":value,"source_id":sid,"unit":unit,"period":period,"excerpt":excerpt}
        return key
    def calc(self,key,op,keys,unit,period,note=""):
        inputs=[self.raw.get(k,{}).get("value") for k in keys]
        val=compute(op,inputs)
        self.metrics[key]={"value":val,"unit":unit,"formula":op,"input_keys":keys,"input_source_ids":list(dict.fromkeys(self.raw[k]["source_id"] for k in keys if k in self.raw)),"period":period,"notes":note}
        return val
    def collect_company(self,ticker):
        rows=annual_ledger(ticker,self.box.as_of,self.box.research_config.get("annual_years",3)) if self.box.source_enabled("sec_edgar") else []
        for r in rows:
            end=r["period_end"]
            if not r["facts"]:continue
            latest=max(x["filed"] for x in r["facts"].values())
            sid=self.box.add("v4_annual",{"ticker":ticker,"title":f"{ticker} annual financial facts {end}","url":next(iter(r["facts"].values()))["source_url"],"period_end":end,"published_at":latest,"facts":r["facts"],"archive":True})
            prefix=f"{ticker}.annual.{end}."
            for k,v in r["facts"].items():self.add(prefix+k,abs(v["value"]) if k=="capex" else v["value"],sid,"USD/share" if k=="eps" else "USD",end, v["key"])
            for k in ("revenue","gross_profit","operating_income","net_income","ocf","capex","eps","assets","equity"):
                self.calc(prefix+k,"identity",[prefix+k],"USD/share" if k=="eps" else "USD",end)
            for k,num in (("gross_margin","gross_profit"),("operating_margin","operating_income"),("net_margin","net_income"),("capex_intensity","capex"),("cash_conversion","ocf")):
                self.calc(prefix+k,"ratio",[prefix+num,prefix+("net_income" if k=="cash_conversion" else "revenue")],"ratio",end)
            self.calc(prefix+"fcf","subtract",[prefix+"ocf",prefix+"capex"],"USD",end,"cash CAPEX definition; no lease principal adjustment")
            self.calc(prefix+"fcf_margin","fcf_margin",[prefix+"ocf",prefix+"capex",prefix+"revenue"],"ratio",end)
            if len(rows)>1 and r is not rows[0]:
                prev=rows[rows.index(r)-1]["period_end"]
                if 330<(date.fromisoformat(end)-date.fromisoformat(prev)).days<400:
                    self.calc(prefix+"revenue_growth","growth",[prefix+"revenue",f"{ticker}.annual.{prev}.revenue"],"ratio",end)
        self.tables[ticker+"_annual"]=[r["period_end"] for r in rows]
        if ticker==self.box.ticker and self.box.source_enabled("sec_edgar"):
            reg=snapshot.facts(ticker,self.box.as_of)
            ends=sorted({v["period_end"] for k,v in reg.items() if ".revenue_q." in k})[-int(self.box.research_config.get("quarter_limit",8)):]
            self.tables[ticker+"_quarter_history"]=ends
            for end in ends:
                facts={k:reg.get(f"{ticker}.{tag}.{end}") for k,tag in (("revenue","revenue_q"),("net_income","net_income_q"),("ocf","cfo_q"))}
                facts={k:v for k,v in facts.items() if v}
                if not facts:continue
                sid=self.box.add("v4_quarter_archive",{"ticker":ticker,"title":f"{ticker} archived quarterly facts {end}","url":next(iter(facts.values()))["source_url"],"period_end":end,"published_at":max(x["filed"] for x in facts.values()),"facts":facts,"archive":True})
                pr=f"{ticker}.history.{end}."
                for k,v in facts.items():self.add(pr+k,v["value"],sid,"USD",end,v["key"]);self.calc(pr+k,"identity",[pr+k],"USD",end)
                self.calc(pr+"net_margin","ratio",[pr+"net_income",pr+"revenue"],"ratio",end)
        docs=self.box.documents_for(ticker,include_uploads=False)
        if ticker=="NVDA":
            candidates=[r for r in docs if r.get("document_type")=="official_announcement" and r.get("period_end") and "financial results" in r["text"][:500].lower()]
        else:candidates=[r for r in docs if r.get("document_type")=="10-Q"]
        if not candidates:
            self.warnings.append(ticker+" latest quarter structured statement unavailable");return
        rec=max(candidates,key=lambda x:x["period_end"])
        try:parsed=parse_statements(rec,ticker)
        except ValueError as e:self.warnings.append(ticker+" "+str(e));return
        end=rec["period_end"];self.tables[ticker+"_quarter"]=end
        sid=self.box.add("v4_statement",{"ticker":ticker,"title":rec["title"]+" - extracted statement rows","url":rec["url"],"published_at":rec["published_at"],"period_end":end,"rows":parsed,"sha256":rec.get("sha256"),"retrieved_at":rec.get("retrieved_at"),"source":rec.get("source")})
        prefix=f"{ticker}.quarter."
        balance={"current_assets","current_liabilities","equity","assets","liabilities","cash","short_debt","long_debt","receivables","inventory","short_investments","shares"}
        for key,item in parsed.items():
            vals=item["values"];unit="USD/share" if key=="eps" else "shares" if key=="shares" else "USD"
            for i,value in enumerate(vals):
                role=("current","prior_balance") if key in balance else ("current","prior_year","ytd","prior_ytd")
                self.add(prefix+key+"."+role[i],value,sid,unit,end if i==0 else role[i],item["excerpt"])
            self.calc(prefix+key,"identity",[prefix+key+".current"],unit,end)
        for k in ("revenue","gross_profit","operating_income","net_income","eps","ocf","capex"):
            self.calc(prefix+k+"_yoy","growth",[prefix+k+".current",prefix+k+".prior_year"],"ratio",end)
        for k,num in (("gross_margin","gross_profit"),("operating_margin","operating_income"),("net_margin","net_income"),("capex_intensity","capex"),("cash_conversion","ocf")):
            den="net_income" if k=="cash_conversion" else "revenue"
            self.calc(prefix+k,"ratio",[prefix+num+".current",prefix+den+".current"],"ratio",end)
            self.calc(prefix+k+"_prior","ratio",[prefix+num+".prior_year",prefix+den+".prior_year"],"ratio","prior comparable quarter")
        self.calc(prefix+"fcf","subtract",[prefix+"ocf.current",prefix+"capex.current"],"USD",end,"cash CAPEX only; not issuer-adjusted FCF")
        self.calc(prefix+"fcf_prior","subtract",[prefix+"ocf.prior_year",prefix+"capex.prior_year"],"USD","prior comparable quarter")
        self.calc(prefix+"fcf_margin","fcf_margin",[prefix+"ocf.current",prefix+"capex.current",prefix+"revenue.current"],"ratio",end)
        self.calc(prefix+"fcf_margin_prior","fcf_margin",[prefix+"ocf.prior_year",prefix+"capex.prior_year",prefix+"revenue.prior_year"],"ratio","prior comparable quarter")
        self.calc(prefix+"current_ratio_prior","ratio",[prefix+"current_assets.prior_balance",prefix+"current_liabilities.prior_balance"],"multiple","prior fiscal year end")
        self.calc(prefix+"operating_income_share","ratio",[prefix+"operating_income.current",prefix+"net_income.current"],"ratio",end,"Operating income / net income; not a profitability margin")
        self.calc(prefix+"current_ratio","ratio",[prefix+"current_assets.current",prefix+"current_liabilities.current"],"multiple",end)
        self.calc(prefix+"debt_equity","debt_equity",[prefix+"short_debt.current",prefix+"long_debt.current",prefix+"equity.current"],"ratio",end,"Interest-bearing debt lines only; leases excluded")
        self.calc(prefix+"debt","sum",[prefix+"short_debt.current",prefix+"long_debt.current"],"USD",end,"excludes leases")
        self.calc(prefix+"receivables_growth_since_fy","growth",[prefix+"receivables.current",prefix+"receivables.prior_balance"],"ratio",end)
        self.calc(prefix+"inventory_growth_since_fy","growth",[prefix+"inventory.current",prefix+"inventory.prior_balance"],"ratio",end)
        if rows:
            annual=f"{ticker}.annual.{rows[-1]['period_end']}."
            suffix="ytd" if ticker=="NVDA" else "current";prev_suffix="prior_ytd" if ticker=="NVDA" else "prior_year"
            # Approximate trailing diluted EPS from reported FY + YTD minus comparable prior YTD.
            self.calc(f"{ticker}.valuation.approx_ttm_eps","ttm",[annual+"eps",prefix+"eps."+suffix,prefix+"eps."+prev_suffix],"USD/share",end,"Approximation: FY EPS + current YTD EPS - prior YTD EPS; weighted share denominators differ")
            self.tables[ticker+"_ttm_inputs"]=[annual+"eps",prefix+"eps."+suffix,prefix+"eps."+prev_suffix]
    def collect_market(self):
        t=self.box.ticker;self.box.get_price_history()
        pid=self.box.price_id;p=self.box.sources[pid];end=p["summary"]["last_date"]
        self.add(t+".close",p["close"],pid,"USD/share",end)
        if t+"_ttm_inputs" in self.tables:self.calc(t+".valuation.approx_trailing_pe","price_eps",[t+".close"]+self.tables[t+"_ttm_inputs"],"multiple",end,"Approximate trailing GAAP EPS; not exact reported TTM EPS")
        self.calc(t+".valuation.pb","price_book",[t+".close",t+".quarter.shares.current",t+".quarter.equity.current"],"multiple",end,"Price / latest common book value per period-end share. Missing if no period-end shares.")
        self.box.calculate_risk_metrics()
        # only matched adjusted price samples; do not use stale unmatched dates.
        try:
            b=self.box.load_prices("SPY")
            bid=self.box.add("v4_benchmark",{"ticker":"SPY","title":"SPY adjusted price benchmark","url":b["url"],"retrieved_at":b["retrieved_at"],"dates":b["dates"],"adjusted_close":b["adjusted_close"],"data_mode":b["data_mode"]})
            x=market_comparison(p,b)
            self.tables["market_comparison"]={"source_ids":[pid,bid],**x}
        except Exception as e:self.warnings.append("Benchmark unavailable: "+type(e).__name__)
    def result(self):
        return enrich({"raw":self.raw,"metrics":self.metrics,"tables":self.tables,"warnings":self.warnings})
def market_comparison(a,b):
    A=dict(zip(a["dates"],a["adjusted_close"]));B=dict(zip(b["dates"],b["adjusted_close"]))
    ds=sorted(A.keys()&B.keys())
    if len(ds)<30:raise ValueError("Insufficient aligned date observations")
    # each aligned return covers same observation interval
    x=[A[v]/A[u]-1 for u,v in zip(ds,ds[1:])];y=[B[v]/B[u]-1 for u,v in zip(ds,ds[1:])]
    return {"first_date":ds[0],"last_date":ds[-1],"observations":len(ds),"stock_total_return":A[ds[-1]]/A[ds[0]]-1,"benchmark_total_return":B[ds[-1]]/B[ds[0]]-1,"excess_return":A[ds[-1]]/A[ds[0]]-B[ds[-1]]/B[ds[0]],"beta":statistics.covariance(x,y)/statistics.variance(y),"correlation":statistics.correlation(x,y),"tracking_error":statistics.stdev([i-j for i,j in zip(x,y)])*math.sqrt(252),"dates":ds,"stock_index":[100*A[d]/A[ds[0]] for d in ds],"benchmark_index":[100*B[d]/B[ds[0]] for d in ds]}
def verify(data,sources):
    problems=[]; raw=data["raw"]
    for k,v in raw.items():
        if v["source_id"] not in sources:problems.append(k+": missing source");continue
        source=sources[v["source_id"]]
        if source["kind"]=="v4_statement":
            field=k.split(".")[2];role=k.split(".")[-1]
            i={"current":0,"prior_balance":1,"prior_year":1,"ytd":2,"prior_ytd":3}[role]
            if field not in source["rows"] or source["rows"][field]["values"][i]!=v["value"]:problems.append(k+": raw row mismatch")
        elif source["kind"] in ("v4_annual","v4_quarter_archive"):
            field=k.split(".")[-1]
            expect=source["facts"][field]["value"]
            if field=="capex":expect=abs(expect)
            if expect!=v["value"]:problems.append(k+": archive fact mismatch")
        elif source["kind"]=="prices" and v["value"]!=source["close"]:problems.append(k+": close mismatch")
    for k,m in data["metrics"].items():
        val=compute(m["formula"],[raw.get(x,{}).get("value") for x in m["input_keys"]])
        if (val is None)!=(m["value"] is None) or val is not None and not math.isclose(val,m["value"],rel_tol=1e-13,abs_tol=1e-8):problems.append(k+": mismatch")
    m=data["tables"].get("market_comparison")
    if m:
        a,b=(sources[x] for x in m["source_ids"]);recalc=market_comparison(a,b)
        for k,v in recalc.items():
            if m[k]!=v:problems.append("market comparison "+k)
    return problems

def annual_crosscheck(data,sources,as_of):
    """Cross-check captured XBRL registry figures against archived original annual statement rows.
    This is internal cross-format verification; not a live SEC API re-download.
    """
    checks=[]
    for ticker in ("NVDA","MSFT"):
        ends=data["tables"].get(ticker+"_annual",[])
        if len(ends)!=3:continue
        docs=[r for r in snapshot.documents(ticker,as_of) if r.get("document_type")=="10-K" and r.get("period_end")==ends[-1]]
        if not docs:continue
        rec=docs[0];s=re.sub(r"\s+"," ",rec["text"])
        if ticker=="NVDA":
            a=s.lower().find("consolidated statements of income (in millions, except per share data) year ended")
            b=s.lower().find("consolidated statements of comprehensive income",a+1)
            c=s.lower().find("consolidated statements of cash flows (in millions) year ended",b)
            labels={"revenue":"Revenue","gross_profit":"Gross profit","operating_income":"Operating income","net_income":"Net income","eps":"Diluted"}
            cflabels={"ocf":"Net cash provided by operating activities","capex":"Purchases related to property and equipment and intangible assets"}
        else:
            a=s.lower().find("year ended june 30, 2026 2025 2024 revenue:")
            # generic year labels for this fixed historical archive, explicitly date anchored
            b=s.lower().find("comprehensive in come statements",a+1)
            c=s.lower().find("cash flows s tatements (in millions) year ended",b)
            labels={"revenue":"Total revenue","gross_profit":"Gross margin","operating_income":"Operating income","net_income":"Net income","eps":"Diluted"}
            cflabels={"ocf":"Net cash from operations","capex":"Additions to property and equipment"}
        if a<0 or b<0:continue
        # cash flow labels may first occur in management notes; bounded after statement area
        groups=[(s[a:b],labels),(s[c:c+10000] if c>=0 else "",cflabels)]
        for text,mapping in groups:
            for name,label in mapping.items():
                try:vals,excerpt=row(text,re.escape(label),3,1 if name=="eps" else 1e6)
                except ValueError:continue
                for end,val in zip(reversed(ends),vals):
                    if name=="capex":val=abs(val)
                    key=f"{ticker}.annual.{end}.{name}";item=data["raw"].get(key)
                    if not item:continue
                    checks.append({"key":key,"captured_value":item["value"],"statement_value":val,"status":"match" if math.isclose(item["value"],val,rel_tol=1e-9,abs_tol=.01) else "mismatch","source_id":item["source_id"],"filing_url":rec["url"],"filing_date":rec["published_at"],"excerpt":excerpt})
    return checks

def enrich(data):
    raw=data["raw"];metrics=data["metrics"]
    for t in ("NVDA","MSFT"):
        p=t+".quarter.";end=data["tables"].get(t+"_quarter")
        if not end:continue
        specs={"fcf_yoy":("fcf_growth",[p+"ocf.current",p+"capex.current",p+"ocf.prior_year",p+"capex.prior_year"],"ratio")}
        for k,n,d in [("gross_margin","gross_profit","revenue"),("operating_margin","operating_income","revenue"),("net_margin","net_income","revenue"),("capex_intensity","capex","revenue"),("cash_conversion","ocf","net_income")]:
            specs[k+"_delta_pp"]=("margin_delta",[p+n+".current",p+d+".current",p+n+".prior_year",p+d+".prior_year"],"pp")
        for name,(op,keys,unit) in specs.items():
            operands=[raw.get(k,{}).get("value") for k in keys]
            metrics[p+name]={"value":compute(op,operands),"unit":unit,"formula":op,"input_keys":keys,"input_source_ids":list(dict.fromkeys(raw[k]["source_id"] for k in keys if k in raw)),"period":end,"notes":"Comparable prior-year quarter; pp means percentage points"}
    for t in ("NVDA","MSFT"):
        periods=data["tables"].get(t+"_annual",[])
        for prev,curr in zip(periods,periods[1:]):
            pref=f"{t}.annual.{curr}.";old=f"{t}.annual.{prev}."
            for name,den in (("roe","equity"),("roa","assets")):
                keys=[pref+"net_income",pref+den,old+den]
                metrics[pref+name]={"value":compute("average_balance_return",[raw.get(k,{}).get("value") for k in keys]),"unit":"ratio","formula":"average_balance_return","input_keys":keys,"input_source_ids":list(dict.fromkeys(raw[k]["source_id"] for k in keys if k in raw)),"period":curr,"notes":"Net income divided by average beginning and ending balance"}
        end=data["tables"].get(t+"_quarter")
        if not periods or not end:continue
        ap=f"{t}.annual.{periods[-1]}.";q=t+".quarter."
        cur="ytd" if t=="NVDA" else "current";prev="prior_ytd" if t=="NVDA" else "prior_year"
        def ttmkeys(field):return [ap+field,q+field+"."+cur,q+field+"."+prev]
        specs={t+".ttm."+f:("ttm",ttmkeys(f),"USD") for f in ("revenue","operating_income","net_income","ocf","capex")}
        specs[t+".ttm.fcf"]=("ttm_fcf",ttmkeys("ocf")+ttmkeys("capex"),"USD")
        if t+".close" in raw:specs[t+".valuation.ttm_fcf_yield"]=("fcf_yield",ttmkeys("ocf")+ttmkeys("capex")+[t+".close",q+"shares.current"],"ratio")
        for key,(op,keys,unit) in specs.items():
            metrics[key]={"value":compute(op,[raw.get(k,{}).get("value") for k in keys]),"unit":unit,"formula":op,"input_keys":keys,"input_source_ids":list(dict.fromkeys(raw[k]["source_id"] for k in keys if k in raw)),"period":end,"notes":"Latest reported fiscal year + current YTD - comparable prior YTD; cash CAPEX definitions; yield uses latest known shares and price, not exact contemporaneous market cap"}
    return data

def insights(data,ticker):
    """Explicit, reproducible cross-metric observations; no unsupported causal claims."""
    m=data["metrics"];p=ticker+".quarter.";out=[]
    def get(k):return m.get(k,{}).get("value")
    def item(text,keys):
        ids=list(dict.fromkeys(i for k in keys for i in m.get(k,{}).get("input_source_ids",[])))
        out.append({"text":text,"metric_keys":keys,"source_ids":ids})
    rev,cap,fcf=(get(p+k) for k in ("revenue_yoy","capex_yoy","fcf_yoy"))
    if all(x is not None for x in (rev,cap,fcf)):
        item(f"Quarterly revenue grew {rev*100:.1f}% YoY; cash CAPEX changed {cap*100:+.1f}% and FCF changed {fcf*100:+.1f}%. Cash CAPEX growth {'outpaced' if cap>rev else 'lagged'} revenue growth, a signal to monitor rather than proof of future investment returns.",[p+k for k in ("revenue_yoy","capex_yoy","fcf_yoy")])
    gm,op,fcfm=(get(p+k) for k in ("gross_margin_delta_pp","operating_margin_delta_pp","fcf_margin"))
    if all(x is not None for x in (gm,op,fcfm)):
        item(f"Gross margin changed {gm*100:+.1f}pp YoY, operating margin {op*100:+.1f}pp; current cash FCF margin is {fcfm*100:.1f}%. Different changes distinguish accounting profitability from cash conversion.",[p+k for k in ("gross_margin_delta_pp","operating_margin_delta_pp","fcf_margin")])
    ar,inv,cr=(get(p+k) for k in ("receivables_growth_since_fy","inventory_growth_since_fy","current_ratio"))
    if all(x is not None for x in (ar,inv,cr)):
        item(f"Receivables changed {ar*100:+.1f}% and inventory {inv*100:+.1f}% since fiscal year end; current ratio {cr:.2f}x. Monitor collection and inventory turnover; period-end balances are not directly comparable with YoY flow growth.",[p+k for k in ("receivables_growth_since_fy","inventory_growth_since_fy","current_ratio")])
    return out
