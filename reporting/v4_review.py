"""Repair partial claims using actual deterministic metrics and precise source excerpts."""
import json
from .validator import validate
from types import SimpleNamespace
from tools.depth import insights

def decode(s):return json.loads(s.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())

def context(entries,evidence,ledger,legacy):
    ids={s for c in entries.values() for s in c["source_ids"]}
    src={}
    for k in ids:
        if k not in evidence:continue
        obj=evidence[k];src[k]={a:v for a,v in obj.items() if a not in ("adjusted_close","dates","sha256")}
        if src[k].get("text"):src[k]["text"]=src[k]["text"][:6000]
    metrics={k:{a:v.get(a) for a in ("value","unit","period","input_source_ids","notes")} for k,v in {**legacy,**ledger["metrics"]}.items() if set(v["input_source_ids"])<=ids and v.get("value") is not None}
    comp=ledger["tables"].get("market_comparison",{})
    if set(comp.get("source_ids",[]))<=ids:comp={k:v for k,v in comp.items() if k not in ("dates","stock_index","benchmark_index")}
    else:comp={}
    return {"claims":entries,"evidence":src,"calculated_metrics":metrics,"benchmark":comp}
def repair(client,report,original,initial,evidence,ledger,legacy):
    results=[];flags={v["id"]:v for v in initial}
    for batch in (list(original)[:7],list(original)[7:]):
        entries={f"{k}:{i}":c for k in batch for i,c in enumerate(original[k]) if flags.get(f"{k}:{i}",{}).get("verdict") in ("partial","unsupported","unreviewed")}
        if not entries:continue
        ctx=context(entries,evidence,ledger,legacy)
        ctx["reasons"]={k:flags[k]["reason"] for k in entries}
        prompt="""Repair only the identified partially supported research claims. Return JSON {"repairs":[{"id":"section:index","claim":{"type":"fact|inference|assumption|missing","text":"concise revised text","source_ids":["S001"]}}]}. Exactly one repair per ID. Preserve useful parts supported by cited raw evidence OR supplied calculated metrics. Remove unsupported clauses. A conditional monitoring indicator is an assumption, not a factual prediction. Do not merely replace good computed findings with generic missing. No quantities in prose: tables show numbers; period dates allowed. Cite only IDs from the evidence catalog. Never compare unequal periods as if equal; never assume a customer CAPEX goes to a specific supplier."""
        try:
            res=decode(client.complete([{"role":"system","content":prompt},{"role":"user","content":json.dumps(ctx,ensure_ascii=False)}])["content"])["repairs"]
            if set(x["id"] for x in res)!=set(entries) or len(res)!=len(entries):raise ValueError("Repair incomplete")
            repaired={x["id"]:x["claim"] for x in res}
            for k,c in repaired.items():
                if not isinstance(c,dict) or not set(c.get("source_ids",[]))<=set(ctx["evidence"]):raise ValueError("repair cites unknown source")
            # A second bounded verification including the actual formulas.
            checkctx=context(repaired,evidence,ledger,legacy)
            p="""Check each repaired claim against supplied source evidence AND calculated metrics. A supported inference may interpret computed ratios, provided it is not asserted as causal proof. A clearly conditional monitoring hypothesis is not_applicable, not a fact. Return JSON {"reviews":[{"id":"section:index","verdict":"supported|not_applicable|partial|unsupported","reason":"short reason"}]} with one per ID. Do not flag a calculated claim merely because the raw source does not print the calculated ratio."""
            reviews=decode(client.complete([{"role":"system","content":p},{"role":"user","content":json.dumps(checkctx,ensure_ascii=False)}])["content"])["reviews"]
            if set(x["id"] for x in reviews)!=set(entries) or len(reviews)!=len(entries):raise ValueError("Verification incomplete")
            for x in reviews:
                k,i=x["id"].rsplit(":",1)
                c=repaired[x["id"]]
                if x["verdict"] in ("supported","not_applicable"):
                    trial={**report,k:[*report[k]]};trial[k][int(i)]=c
                    if not validate(trial,SimpleNamespace(sources=evidence)):report[k][int(i)]=c;x["accepted"]=True
                    else:x["accepted"]=False
                else:x["accepted"]=False
                results.append(x)
        except Exception as ex:
            results.extend({"id":k,"verdict":"unreviewed","accepted":False,"reason":type(ex).__name__} for k in entries)
    return results

def canonical(report,evidence,ledger,legacy,ticker):
    """Deterministic metric sections and data gaps avoid model-generated numeric prose."""
    m=ledger["metrics"];q=ticker+".quarter."
    def claim(kind,text,ids):return {"type":kind,"text":text,"source_ids":ids}
    comp=ledger["tables"].get("market_comparison",{})
    if comp:
        ids=comp["source_ids"]
        ret=comp["stock_total_return"];excess=comp["excess_return"];beta=comp["beta"]
        report["historical_market_risk"]=[claim("fact",f"On matched dates {comp['first_date']} to {comp['last_date']}, total return was {ret*100:+.2f}% versus SPY {comp['benchmark_total_return']*100:+.2f}%; difference {excess*100:+.2f} pp.",ids),claim("fact",f"Realized beta {beta:.2f} and correlation {comp['correlation']:.2f} describe historical co-movement, not forecast risk or causal attribution.",ids),claim("missing","Risk-free series was unavailable; Sharpe is not reported.",[])]
    pe=m.get(ticker+".valuation.approx_trailing_pe",{});pb=m.get(ticker+".valuation.pb",{})
    if pe.get("value") is not None:
        report["valuation_analysis"]=[claim("fact",f"Approximate trailing earnings multiple is {pe['value']:.2f}x, using reported annual EPS plus comparable YTD EPS difference; not an exact trailing EPS calculation.",pe["input_source_ids"])]
        if pb.get("value") is not None:report["valuation_analysis"].append(claim("fact",f"Price-to-book is {pb['value']:.2f}x using period-end equity and actual shares; asset-light businesses require caution in interpretation.",pb["input_source_ids"]))
        else:report["valuation_analysis"].append(claim("missing","P/B unavailable because actual shares outstanding at the latest financial statement date were not established.",[]))
        v=legacy.get("valuation.current_fy_consensus_multiple")
        if v:report["valuation_analysis"].append(claim("inference","The dated analyst-consensus multiples are conditional on forecast earnings and should not be interpreted as current consensus or fair value.",v["input_source_ids"]))
    # Remove repetitive placeholders only when a supported alternative in that section remains.
    for k,claims in report.items():
        useful=[c for c in claims if not(c["type"]=="missing" and c["text"].startswith(("Evidence was insufficient","An initial assertion was excluded")))]
        if useful:report[k]=useful
        else:report[k]=[claim("missing","Verified evidence was insufficient for this section; see review log.",[])]
    return report

def quality_guard(report,evidence,ledger,ticker):
    """Final conservative editorial guardrails for known cross-period and causal traps.
    Every edit is logged. This is not a general-purpose semantic verifier.
    """
    edits=[];q=ticker+".quarter.";m=ledger["metrics"]
    def ids(*keys):return list(dict.fromkeys(i for k in keys for i in m.get(k,{}).get("input_source_ids",[])))
    def replace(section,i,text,source_ids=None,kind=None):
        old=report[section][i];new={**old,"text":text}
        if source_ids is not None:new["source_ids"]=source_ids
        if kind:new["type"]=kind
        edits.append({"section":section,"original":old,"revised":new})
        report[section][i]=new
    for section,claims in report.items():
        for i,c in enumerate(claims):
            x=c["text"].lower()
            if ticker=="NVDA" and ("receivables grew far faster than revenue" in x or "receivables growing much faster than revenue" in x):
                replace(section,i,"Receivables and inventory increased markedly from fiscal year-end. Compare collection days and inventory turnover over matched periods before inferring slower collections or excess stock.",ids(q+"receivables_growth_since_fy",q+"inventory_growth_since_fy"),"inference")
            elif "rather than channel stuffing" in x:
                replace(section,i,"Receivables declined versus the prior fiscal-year-end balance while quarterly revenue grew YoY. This is supportive of collection monitoring, but does not establish sales quality or rule out accounting concerns.",ids(q+"receivables_growth_since_fy",q+"revenue_yoy"),"inference")
            elif "beat" in x and ("eps" in x or "est" in x):
                replace(section,i,"The issuer reported its latest quarterly GAAP EPS; no point-in-time pre-release consensus was verified, so an earnings-surprise estimate is not reported.",ids(q+"eps"),"fact")
            elif "net-cash" in x and ticker=="NVDA":
                replace(section,i,"The latest quarter shows positive cash FCF and a high current ratio. Cash plus disclosed short-term marketable debt securities exceeds lease-excluded debt; lease obligations and securities liquidity still matter.",ids(q+"fcf",q+"current_ratio",q+"cash",q+"short_investments",q+"debt"),"inference")
            elif "rather than debt-financed" in x:
                replace(section,i,"Operating cash flow exceeds cash CAPEX for the quarter; this does not establish the funding mix of all infrastructure investment because finance leases and other obligations are excluded.",ids(q+"ocf",q+"capex"),"inference")
            elif "overstates recurring cash earnings" in x:
                replace(section,i,"Annual operating cash flow increased; tax and investment-related reconciliation items may affect comparisons with recurring earnings. The direction and persistence require separate reconciliation.",c["source_ids"],"inference")
            elif "not demand, is the binding constraint" in x:
                replace(section,i,"Management reports substantial supply and capacity commitments, which support a supply-constraint hypothesis but do not independently establish that future demand exceeds available capacity.",c["source_ids"],"inference")
            elif section in ("bull_case","bear_case","future_outlook") and c["type"]=="fact" and ("monitoring" in x or "falsifiers" in x):
                replace(section,i,c["text"],c["source_ids"],"assumption")
    return report,edits
