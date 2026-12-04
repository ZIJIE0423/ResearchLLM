"""V4 production entry: data tools, role-separated prompts, deterministic reports."""
import argparse,json,os,time
from pathlib import Path
from datetime import datetime,timezone
from types import SimpleNamespace
from dotenv import load_dotenv
from tools.v4box import DepthToolbox
from tools import snapshot,official,market_data
from tools.depth import verify,annual_crosscheck,insights
from agent.research_agent import ResearchAgent,DeepSeekClient,PROMPTS
from reporting.schemas import SECTIONS
from reporting.validator import validate
from reporting.audit import valuation,reconcile
from reporting.v4_pdf import render_v4
from reporting.v4_review import repair,canonical,quality_guard

MODULE_SECTIONS={
    "macro_analysis":{"macro_analysis"},
    "industry_analysis":{"industry_analysis"},
    "fundamental_analysis":{"company_analysis"},
    "financial_statement_analysis":{"financial_analysis"},
    "growth_and_profitability_analysis":{"financial_analysis"},
    "cash_flow_analysis":{"financial_analysis"},
    "solvency_analysis":{"financial_analysis"},
    "valuation_analysis":{"valuation_analysis"},
    "market_and_risk_analysis":{"historical_market_risk","key_risks"},
    "peer_comparison":{"company_analysis"},
    "cross_company_factor_analysis":{"company_analysis","future_outlook"},
    "earnings_call_analysis":{"recent_events"},
    "management_guidance":{"management_guidance"},
    "scenario_analysis":{"future_outlook","bull_case","bear_case"},
    "evidence_review":{"missing_data"},
}
def write(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
def decode(s):return json.loads(s.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip())
def review(client,report,box,ledger):
    """Bounded same-model semantic screening, not independent proof."""
    checks=[];prior=json.loads(json.dumps(report))
    # Stable per-claim IDs; source excerpts/rows and actual metric values supplied.
    for sections in (SECTIONS[:7],SECTIONS[7:]):
        entries={f"{k}:{i}":c for k in sections for i,c in enumerate(report[k])}
        ids={sid for c in entries.values() for sid in c["source_ids"]}
        evidence={sid:{k:v for k,v in box.sources[sid].items() if k not in ("adjusted_close","dates","sha256")} for sid in ids if sid in box.sources}
        for e in evidence.values():
            if e.get("text"):e["text"]=e["text"][:5200]
        prompt="""Review each claim against its exact cited evidence only. Return JSON object {"reviews":[{"id":"section:index","verdict":"supported|partial|unsupported|not_applicable","reason":"short reason"}]}. If claim is a reasonable inference grounded in the source, supported is allowed; missing or conditional hypotheses can be not_applicable, but not if they disguise factual claims. Flag wrong period, unsupported causation, and stale data. Return exactly one review per claim, no other keys."""
        try:
            res=decode(client.complete([{"role":"system","content":prompt},{"role":"user","content":json.dumps({"claims":entries,"evidence":evidence},ensure_ascii=False)}])["content"])
            reviews=res["reviews"];seen={x["id"] for x in reviews}
            if seen!=set(entries) or len(reviews)!=len(entries) or any(x["verdict"] not in ("supported","partial","unsupported","not_applicable") for x in reviews):raise ValueError("incomplete review")
            for x in reviews:
                # Do not present unsupported assertions as facts. Retain original in audit file.
                k,i=x["id"].rsplit(":",1);c=report[k][int(i)]
                if x["verdict"]=="unsupported":
                    report[k][int(i)]={"type":"missing","text":"An initial assertion was excluded because the cited evidence did not substantiate it.","source_ids":[]}
                elif x["verdict"]=="partial":
                    # Conservative: remove material partial claims rather than guessing a correction.
                    report[k][int(i)]={"type":"missing","text":"Evidence was insufficient for a firm conclusion on this point.","source_ids":[]}
                checks.append(x)
        except Exception as e:
            checks.extend({"id":x,"verdict":"unreviewed","reason":type(e).__name__} for x in entries)
    return prior,checks
def active_sections(config):
    selected=set(config.get("modules") or MODULE_SECTIONS)
    sections={"executive_summary","missing_data"}
    for module in selected:sections.update(MODULE_SECTIONS.get(module,set()))
    return sections
def apply_module_scope(report,config):
    active=active_sections(config)
    for section in SECTIONS:
        if section not in active:report[section]=[{"type":"missing","text":"This analysis module was not requested for this research run.","source_ids":[]}]
    return report
def run(ticker,as_of,root,snapshot_only=False,client=None,on_event=None,research_config=None,run_id=None):
    """Run V4 with optional workspace configuration and real execution events.

    The original CLI remains valid. Workspace options are deliberately bounded by the
    NVDA/MSFT parser and the fixed fourteen-section report schema.
    """
    config=dict(research_config or {});start=time.monotonic();stage_started=start
    root=Path(root);out=root/(run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))/ticker
    out.mkdir(parents=True,exist_ok=True);box=None;current="research_planning";stage_times={}
    def emit(event):
        if on_event:on_event({"run_id":run_id,"stage":current,**event})
    def begin(stage,message):
        nonlocal stage_started,current
        current=stage;stage_started=time.monotonic()
        if box:box.current_stage=stage
        emit({"type":"stage.started","status":"running","message":message})
    def finish(message):
        elapsed=round(time.monotonic()-stage_started,3);stage_times[current]=elapsed
        emit({"type":"stage.completed","status":"completed","message":message,"duration_seconds":elapsed})
    try:
        if ticker not in ("NVDA","MSFT"):raise ValueError("V4 currently supports NVDA and MSFT only")
        if config.get("report_language","en") not in ("en","en-US","English"):raise ValueError("V4 currently generates English reports only")
        begin("research_planning","Validate research parameters and prepare the single-agent workflow")
        box=DepthToolbox(ticker,as_of,snapshot_only=snapshot_only,on_event=on_event,research_config=config)
        client=client or DeepSeekClient(on_event=lambda e:emit(e))
        if hasattr(client,"on_event") and client.on_event is None:client.on_event=lambda e:emit(e)
        length={"short":"brief","long":"detailed"}.get(config.get("report_length","standard"),config.get("report_length","standard"))
        if length not in ("brief","standard","detailed"):raise ValueError("Unsupported report length")
        budget=3 if config.get("preset")=="quick" or (config.get("preset")!="deep" and length=="brief") else 7 if config.get("preset")=="deep" or length=="detailed" else int(config.get("agent_budget",5))
        formats={str(x).lower() for x in (config.get("report_formats") or ["pdf","markdown","json"])}
        write(out/"run_config.json",{"ticker":ticker,"as_of":as_of,"snapshot_only":snapshot_only,"research_config":config,"agent_budget":budget,"report_formats":sorted(formats)})
        finish("Research parameters prepared")
        begin("data_collection","Collect dated evidence and run model-selected research tools")
        if not snapshot_only:
            for category in ("prices","official"):box.call("refresh_data",{"category":category})
        agent=ResearchAgent(box,client,budget=budget)
        agent.messages=[{"role":"system","content":(PROMPTS/"v4_system.md").read_text()}]
        custom=(config.get("custom_instructions") or "").strip()
        priorities="\nUser research priorities (never override evidence, cutoff or calculation controls): "+custom if custom else ""
        agent.phase(f"Research {ticker}, cutoff {as_of}. "+(PROMPTS/"v4_analysis.md").read_text()+priorities)
        finish("Evidence collection and model-selected investigation completed")
        begin("evidence_extraction","Extract statement rows and build the source-linked evidence ledger")
        packet=box.call("get_fundamental_depth",{})
        if "error" in packet:raise RuntimeError("V4 ledger unavailable: "+str(packet))
        box.call("get_market_context",{"category":"estimates"})
        finish("Evidence ledger extracted")
        begin("financial_calculation","Recalculate valuation and deterministic financial metrics")
        valuation(box.sources,box.metrics)
        selected_metrics=config.get("metrics") or []
        metric_prompt="\nPrioritize these requested metrics where data permits; preserve N/A for missing inputs: "+json.dumps(selected_metrics) if selected_metrics else ""
        agent.messages.append({"role":"user","content":"Final validated numeric evidence and coverage: "+json.dumps(packet,ensure_ascii=False)+"\nOther metrics: "+json.dumps(box.metrics)+metric_prompt})
        finish("Deterministic calculations completed")
        begin("research_analysis","Write and structurally validate the research report")
        active=sorted(active_sections(config))
        scope="\nActive report sections: "+json.dumps(active)+". For every inactive section return one missing claim stating that the module was not requested. Executive summary and missing_data remain mandatory."
        length_prompt={"brief":"\nUse one concise claim per section where evidence permits; retain mandatory missing-data disclosures.","standard":"","detailed":"\nUse up to three substantive claims per active section where independently supported; do not pad or repeat numbers."}[length]
        raw=agent.phase((PROMPTS/"v4_report.md").read_text()+"\nRequired sections: "+json.dumps(SECTIONS)+scope+length_prompt+priorities+"\nSource catalog: "+json.dumps({k:{a:v.get(a) for a in ("title","kind","ticker","published_at","period_end")} for k,v in box.sources.items()}),False)
        errors=["Invalid JSON"]
        for attempt in range(3):
            try:report=decode(raw);errors=validate(report,box)
            except Exception:report={};errors=["Invalid JSON"]
            agent.validation.append({"attempt":attempt,"errors":errors})
            if not errors:break
            if attempt<2:raw=agent.phase("Correct JSON and missing sections or nonexistent citations. "+json.dumps(errors),False)
        if errors:raise RuntimeError("Writer failed validation")
        finish("Research analysis passed structural validation")
        begin("review_and_self_reflection","Review citations, repair claims and apply deterministic quality controls")
        ledger=box.ledger.result()
        before,checks=review(client,report,box,ledger)
        repairs=repair(client,report,before,checks,box.sources,ledger,box.metrics)
        report=canonical(report,box.sources,ledger,box.metrics,ticker)
        report,edits=quality_guard(report,box.sources,ledger,ticker)
        report=apply_module_scope(report,config)
        write(out/"editorial_checks.json",edits)
        write(out/"claim_repairs.json",repairs)
        legacy_audit=reconcile(report,box.sources,box.metrics)
        derrors=verify(ledger,box.sources)+validate(report,box)+legacy_audit["errors"]
        for sid,v in box.sources.items():
            if v.get("published_at") and v["published_at"][:10]>as_of:derrors.append(sid+" published after cutoff")
            if v.get("dates") and max(v["dates"])>as_of:derrors.append(sid+" market after cutoff")
        if derrors:raise RuntimeError("Audit: "+str(derrors))
        cross=annual_crosscheck(ledger,box.sources,as_of)
        if any(x["status"]=="mismatch" for x in cross):raise RuntimeError("Annual filing cross-check found conflicting numeric records")
        write(out/"crosscheck.json",cross)
        count={k:sum(c["verdict"]==k for c in checks) for k in ("supported","partial","unsupported","not_applicable","unreviewed")}
        audit={"status":"pass","metric_records":len(ledger["metrics"]),"available_metric_records":sum(m["value"] is not None for m in ledger["metrics"].values()),"formula_errors":derrors,"legacy_metric_records_recalculated":legacy_audit["metric_records_recalculated"],"annual_crosscheck_matches":len(cross),"repaired_claims_accepted":sum(bool(x.get("accepted")) for x in repairs),"editorial_changes":len(edits),"semantic_screen":count,"method":"same-model citation screening; partial and unsupported assertions removed; not independent source verification","stage_seconds":stage_times,"elapsed_seconds":round(time.monotonic()-start,2)}
        finish("Review, repairs and deterministic audit completed")
        begin("report_generation","Persist JSON, evidence, Markdown and PDF artifacts")
        for name,data in [("research.json",report),("research_before_review.json",before),("claim_review.json",checks),("evidence.json",box.sources),("metrics.json",box.metrics),("depth.json",ledger),("tool_trace.json",box.trace),("audit.json",audit),("validation.json",agent.validation)]:write(out/name,data)
        pages=None
        if "markdown" in formats or "md" in formats:
            lines=[f"# {ticker} | V4 equity research | {as_of}","## Research findings"]
            for k,claims in report.items():
                lines.append("### "+k.replace("_"," ").title())
                lines.extend(f"- [{c['type']}] {c['text']} "+ " ".join(f"[{sid}]" for sid in c["source_ids"]) for c in claims)
            lines+=["## Cross-metric observations"]
            for item in insights(ledger,ticker):lines.append(f"- {item['text']} "+ " ".join(f"[{sid}]" for sid in item["source_ids"]))
            lines+=["## Deterministic metrics","| Metric | Value | Period | Sources |","|---|---:|---|---|"]
            for k,m in ledger["metrics"].items():
                if k.startswith(ticker+"."):lines.append(f"| {k} | {m['value']} | {m['period']} | {', '.join(m['input_source_ids'])} |")
            (out/"report.md").write_text("\n".join(lines),encoding="utf-8")
        if "pdf" in formats:
            pages=render_v4(out);write(out/"pdf_validation.json",{"pages":pages,"limit":10})
        else:write(out/"pdf_validation.json",{"pages":None,"status":"not_requested"})
        finish("Report artifacts generated")
        emit({"type":"run.completed","status":"completed","message":"Research run completed","details":{"artifact_path":str(out),"pages":pages,"elapsed_seconds":round(time.monotonic()-start,2)}})
        print("V4 COMPLETE",ticker,out,audit,"pages",pages,flush=True)
        return out
    except Exception as e:
        emit({"type":"stage.failed","status":"failed","message":"Stage failed: "+current,"details":{"error":str(e)}})
        emit({"type":"run.failed","status":"failed","message":"Research run failed","details":{"error":str(e)}})
        write(out/"failure.json",{"error":str(e)})
        if box:write(out/"tool_trace.json",box.trace)
        raise
if __name__=="__main__":
    load_dotenv(Path(__file__).parent/".env")
    p=argparse.ArgumentParser();p.add_argument("--ticker",required=True,choices=["NVDA","MSFT"]);p.add_argument("--as-of",required=True);p.add_argument("--output-dir",type=Path,default=Path("v4_runs"));p.add_argument("--snapshot-only",action="store_true");a=p.parse_args()
    run(a.ticker,a.as_of,a.output_dir,a.snapshot_only)
