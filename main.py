import argparse,json,os
from pathlib import Path
from datetime import date,datetime,timezone
from tools.evidence import Toolbox,COMPANIES
from agent.research_agent import ResearchAgent,DeepSeekClient
from reporting.render import render
from reporting.schemas import SECTIONS
from reporting.validator import validate
ROOT=Path(__file__).resolve().parent
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT/".env")
except ImportError: pass

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("doctor")
    a=sub.add_parser("analyze")
    a.add_argument("--ticker",required=True,choices=COMPANIES)
    a.add_argument("--as-of",default=date.today().isoformat(),type=lambda s:date.fromisoformat(s).isoformat())
    a.add_argument("--demo",action="store_true")
    a.add_argument("--snapshot-only",action="store_true",help="Use archived data; disable financial-data network requests")
    a.add_argument("--output-dir",type=Path,default=ROOT/"outputs")
    args=p.parse_args()
    if args.command=="doctor":
        for key in ("DEEPSEEK_API_KEY","DATASINK_API_KEY"): print(key, "configured" if os.getenv(key) else "missing")
        return
    box=Toolbox(args.ticker,args.as_of,args.demo,args.snapshot_only)
    out=args.output_dir/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))/args.ticker
    out.mkdir(parents=True)
    def save(name,value): (out/name).write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False),encoding="utf-8")
    agent=None
    try:
        if args.demo:
            for name in ("resolve_company","list_financial_reports","calculate_financial_ratios","calculate_risk_metrics"): box.call(name,{})
            evidence=box.call("search_local_evidence",{"query":"demand"})
            sid=evidence[0]["source_id"]
            report={s:[{"type":"missing","text":"Synthetic test only; no real-world finding.","source_ids":[]}] for s in SECTIONS}
            report["company_analysis"]=[{"type":"assumption","text":"Hypothetical demand uncertainty in the synthetic fixture.","source_ids":[sid]}]
            errors=validate(report,box)
            if errors: raise RuntimeError(str(errors))
            validation=[{"attempt":0,"errors":[],"mode":"offline fixture; no LLM"}]
        else:
            agent=ResearchAgent(box,DeepSeekClient())
            report=agent.run()
            validation=agent.validation
        save("research.json",report)
        save("validation.json",validation)
        (out/"report.md").write_text(render(report,box),encoding="utf-8")
        print(out)
    except Exception as e:
        save("failure.json",{"error":type(e).__name__,"message":str(e),"validation":agent.validation if agent else []})
        raise SystemExit(f"Run failed: {e}. Diagnostics: {out}")
    finally:
        save("evidence.json",box.sources)
        save("metrics.json",box.metrics)
        save("tool_trace.json",box.trace)
    if not args.demo:
        from reporting.pdf import render_pdf
        from reporting.audit import review_run
        from types import SimpleNamespace
        report,evidence,metrics,audit=review_run(out,DeepSeekClient())
        box.sources=evidence;box.metrics=metrics
        (out/"report.md").write_text(render(report,box),encoding="utf-8")
        pages=render_pdf(out)
        save("pdf_validation.json",{"pages":pages,"page_limit":10})
        print(f"PDF generated: {pages} pages",flush=True)
if __name__=="__main__": main()
