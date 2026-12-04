import sys,json
from pathlib import Path
from types import SimpleNamespace
from dotenv import load_dotenv
from agent.research_agent import DeepSeekClient
from reporting.audit import review_run
from reporting.pdf import render_pdf
from reporting.render import render
from tools.evidence import COMPANIES
load_dotenv(Path(__file__).parent/".env")
run=Path(sys.argv[1]);report,evidence,metrics,audit=review_run(run,DeepSeekClient())
first=next(iter(evidence.values())); ticker=first["ticker"]
box=SimpleNamespace(demo=first.get("synthetic"),ticker=ticker,as_of=first["as_of"],sources=evidence,metrics=metrics,company=dict(zip(("name","provider","market","currency"),COMPANIES[ticker])))
(run/"report.md").write_text(render(report,box),encoding="utf-8")
pages=render_pdf(run);(run/"pdf_validation.json").write_text(json.dumps({"pages":pages,"page_limit":10}),encoding="utf-8")
print(ticker,audit,pages,flush=True)
