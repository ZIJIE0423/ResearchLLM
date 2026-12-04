"""Deterministic metric reconciliation and authoritative coverage check."""
import json,math,re
from pathlib import Path
from tools.financial_metrics import calculate
from tools.risk_metrics import calculate as risk
from reporting.validator import validate
from types import SimpleNamespace

def load(p):return json.loads(p.read_text(encoding="utf-8"))
def write(p,data):p.write_text(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
def valuation(evidence,metrics):
    price=next(((k,v) for k,v in reversed(list(evidence.items())) if v.get("kind")=="prices"),None)
    estimates=next(((k,v) for k,v in reversed(list(evidence.items())) if v.get("kind")=="estimates"),None)
    if not price or not estimates:return
    pid,p=price; eid,e=estimates
    close=p.get("close"); data=e.get("data",{})
    if not isinstance(close,(int,float)) or close<=0:return
    currency=p.get("summary",{}).get("currency")
    for period,label in (("0y","current_fy_consensus_multiple"),("+1y","next_fy_consensus_multiple")):
        row=next((r for r in (data.get("earnings_estimate") or []) if r.get("period")==period and r.get("currency")==currency),None)
        eps=row.get("avg") if row else None
        if isinstance(eps,(int,float)) and math.isfinite(eps) and eps>0:
            metrics["valuation."+label]={"value":close/eps,"unit":"multiple","input_source_ids":[pid,eid],"status":"available","notes":f"Close {p['summary']['last_date']} divided by vendor normalized EPS consensus ({period}) from {e.get('published_at')}; not current consensus, not GAAP trailing P/E."}
def quarterly(evidence,metrics):
    # Results tied to explicit quarter-end dates; archive Q4 gaps are not interpolated.
    rows=[(k,v) for k,v in evidence.items() if v.get("kind")=="financial_fact" and ".revenue_q." in v.get("title","")]
    latest=max(rows,key=lambda kv:kv[1]["period_end"]) if rows else None
    for k,v in evidence.items():
        if v.get("kind")=="official" and v.get("ticker")=="NVDA" and v.get("period_end") and "third quarter fiscal 2027" in v.get("title","").lower():
            text=v.get("text","")
            m=re.search(r"reported revenue for the third quarter ended[^.]*?of \$([\d.]+) billion",text,re.I)
            if m and (not latest or v["period_end"]>latest[1]["period_end"]):
                latest=(k,{**v,"value":float(m.group(1))*1e9})
            gm=re.search(r"GAAP and non-GAAP gross margins were ([\d.]+)%",text,re.I)
            eps=re.search(r"GAAP and non-GAAP earnings per diluted share were \$([\d.]+)",text,re.I)
            for key,match,unit,scale in [("gross_margin",gm,"ratio",.01),("eps",eps,"USD/share",1)]:
                if match:metrics["quarter."+key]={"value":float(match.group(1))*scale,"unit":unit,"input_source_ids":[k],"status":"available","notes":"Official GAAP Q3 FY2027; reported rounded value; quarter ended "+v["period_end"]}
    if latest:
        k,v=latest
        metrics["quarter.revenue"]={"value":v["value"],"unit":"USD","input_source_ids":[k],"status":"available","notes":"Most recent captured quarterly revenue; period ended "+v["period_end"]}
def reconcile(report,evidence,metrics):
    errors=validate(report,SimpleNamespace(sources=evidence))
    expected={}
    q={};quarterly(evidence,q)
    # independently derive all displayed values from original linked records
    for k,v in metrics.items():
        ids=v["input_source_ids"]
        if any(i not in evidence for i in ids):errors.append(f"{k}: missing input source");continue
        if k.startswith("financial."):
            f=dict(evidence[ids[0]]["financials"])
            if not evidence[ids[0]].get("synthetic"):f["price"]=None
            expected[k]=calculate(f).get(k.split(".")[1])
        elif k.startswith("risk."):
            p=evidence[ids[0]]
            expected[k]={**risk(p["adjusted_close"]),"close":p["close"]}.get(k.split(".")[1])
        elif k.startswith("quarter."):
            expected[k]=q.get(k,{}).get("value")
        elif k.startswith("valuation."):
            p,e=evidence[ids[0]],evidence[ids[1]]
            period="0y" if "current_fy" in k else "+1y"
            row=next(r for r in e["data"]["earnings_estimate"] if r["period"]==period and r.get("currency")==p["summary"]["currency"])
            expected[k]=p["close"]/row["avg"]
    for k,x in expected.items():
        v=metrics[k]["value"]
        if (x is None)!=(v is None) or (x is not None and not math.isclose(x,v,rel_tol=1e-10,abs_tol=1e-10)):errors.append(f"{k}: recalculation mismatch")
    cutoff=next(iter(evidence.values()))["as_of"]
    for k,v in evidence.items():
        if v.get("published_at") and v["published_at"][:10]>cutoff:errors.append(f"{k}: after cutoff")
        if v.get("kind")=="prices" and max(v["dates"])>cutoff:errors.append(f"{k}: price after cutoff")
    return {"status":"pass" if not errors else "fail","errors":errors,"metric_records_recalculated":len(expected),"available_metric_records":sum(v["value"] is not None for v in metrics.values()),"section_count":len(report),"source_ids":len(evidence),"limitation":"Numeric reconciliation validates formulas against captured inputs; not assurance of external source accuracy or prose semantics."}
def canonical_metric_sections(report,evidence,metrics):
    # Deterministic prose for statements about calculated risk and valuation;
    # avoids introducing unsupported beta or misleading TTM comparisons.
    def claim(kind,text,ids):return {"type":kind,"text":text,"source_ids":ids}
    risk_id=metrics.get("risk.total_return",{}).get("input_source_ids",[])
    if risk_id:
        r=metrics["risk.total_return"]["value"];vol=metrics["risk.annual_volatility"]["value"];dd=metrics["risk.max_drawdown"]["value"]
        p=evidence[risk_id[0]]["summary"]
        report["historical_market_risk"]=[
            claim("fact",f"Over {p['first_date']} to {p['last_date']}, adjusted-price total return was {'negative' if r<0 else 'nonnegative'}. Annualized volatility and drawdown are shown in the audited table.",risk_id),
            claim("inference","The historical loss-tail statistics illustrate exposure to adverse daily price movements; they are neither forecasts nor measures of market beta.",risk_id),
            claim("missing","Sharpe ratio and beta were not computed; the necessary matched risk-free rate and benchmark inputs were not included in this run.",risk_id)]
    a=metrics.get("valuation.current_fy_consensus_multiple")
    b=metrics.get("valuation.next_fy_consensus_multiple")
    if a and b:
        ids=a["input_source_ids"];p=evidence[ids[0]]["summary"];e=evidence[ids[1]]
        report["valuation_analysis"]=[
            claim("fact",f"Illustrative current- and next-fiscal-year multiples use the close dated {p['last_date']} and vendor normalized EPS consensus dated {e['published_at']}. They are not current consensus or GAAP trailing P/E.",ids),
            claim("inference","The lower next-fiscal-year multiple reflects the vendor's higher expected earnings, not proof of undervaluation; the estimate is conditional on earnings delivery.",ids) if b["value"]<a["value"] else claim("inference","The multiples are sensitive to the vendor earnings forecast; they do not establish fair value.",ids),
            claim("missing","GAAP trailing P/E and P/B are unavailable because comparable TTM EPS and book-value-per-share inputs were not established.",metrics.get("financial.pe",{}).get("input_source_ids",[]))]
    return report
def review_run(run,client=None):
    run=Path(run);report=load(run/"research.json");evidence=load(run/"evidence.json");metrics=load(run/"metrics.json")
    valuation(evidence,metrics)
    quarterly(evidence,metrics)
    if client:
        # Small targeted audit avoids asking model to regenerate every section.
        targets=("financial_analysis","valuation_analysis","historical_market_risk","recent_events")
        selected={k:report[k] for k in targets}
        ids={i for claims in selected.values() for c in claims for i in c.get("source_ids",[])}
        ids.update(i for v in metrics.values() for i in v.get("input_source_ids",[]))
        subset={k:{a:v.get(a) for a in ("title","published_at","period_end","kind","text","financials","value","unit","summary") if v.get(a) is not None} for k,v in evidence.items() if k in ids}
        # No raw news body or original full filing sent by this audit stage.
        for v in subset.values():
            if "text" in v:v["text"]=v["text"][:2900]
        prompt="""Review ONLY these four specified report sections. Return valid JSON object with exactly those four keys; each value an array of 1-3 claims, each with type, text, source_ids. Use supplied evidence and metric records only. Each claim short, citations existing. No beta claims (not computed), no comparison to trailing P/E, no false real-time consensus claims. Clearly distinguish older normalized vendor EPS consensus from GAAP trailing P/E and mention dated price basis. Recent events must use latest official date, never imply collections were exhaustive. Mark unavailable data as missing. Output JSON, no markdown."""
        payload={"sections":selected,"metrics":metrics,"evidence":subset}
        review_errors=[]
        for attempt in range(2):
            try:
                msg=client.complete([{"role":"system","content":prompt},{"role":"user","content":json.dumps(payload,ensure_ascii=False)}])
                raw=msg.get("content","")
                partial=json.loads(raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
                if not isinstance(partial,dict) or set(partial)!=set(targets):raise ValueError("unexpected section keys")
                candidate={**report,**partial}
                outcome=reconcile(candidate,evidence,metrics)
                if outcome["errors"]:raise ValueError(str(outcome["errors"]))
                if not (run/"research_before_review.json").exists():write(run/"research_before_review.json",report)
                report=candidate
                write(run/"review.json",{"status":"model review completed","method":"targeted same-model review of four numeric/event sections; not independent human verification","attempt":attempt+1})
                break
            except Exception as e:
                review_errors.append(type(e).__name__+": "+str(e)[:350])
                payload["previous_error"]=review_errors[-1]
        else:write(run/"review.json",{"status":"review not accepted","errors":review_errors})
    report=canonical_metric_sections(report,evidence,metrics)
    audit=reconcile(report,evidence,metrics)
    write(run/"research.json",report);write(run/"metrics.json",metrics);write(run/"audit.json",audit)
    if audit["errors"]:raise ValueError("Deterministic audit failed: "+str(audit["errors"]))
    return report,evidence,metrics,audit
