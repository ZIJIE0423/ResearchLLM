"""Re-review existing V4 runs with numerical context and cross-check archival rows."""
import sys,json
from pathlib import Path
from dotenv import load_dotenv
from agent.research_agent import DeepSeekClient
from tools.depth import verify,annual_crosscheck,enrich
from reporting.v4_review import repair,canonical,quality_guard
from reporting.v4_pdf import render_v4
from reporting.validator import validate
from reporting.audit import reconcile
from types import SimpleNamespace
load_dotenv(Path(__file__).parent/".env")
p=Path(sys.argv[1]);t=p.name
def load(f):return json.loads((p/f).read_text())
def save(f,v):(p/f).write_text(json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf-8")
e=load("evidence.json");d=enrich(load("depth.json"));m=load("metrics.json");orig=load("research_before_review.json");r=load("research.json");checks=load("claim_review.json")
# First-pass report has original positions; reruns restore same checkpoint.
r=json.loads(json.dumps(orig))
for x in checks:
 if x["verdict"] in ("partial","unsupported"):
  k,i=x["id"].rsplit(":",1)
  r[k][int(i)]={"type":"missing","text":"Evidence was insufficient for a firm conclusion on this point.","source_ids":[]}
repairs=repair(DeepSeekClient(),r,orig,checks,e,d,m)
r=canonical(r,e,d,m,t)
r,edits=quality_guard(r,e,d,t);save("editorial_checks.json",edits)
legacy_audit=reconcile(r,e,m)
errors=verify(d,e)+validate(r,SimpleNamespace(sources=e))+legacy_audit["errors"]
cross=annual_crosscheck(d,e,next(iter(e.values()))["as_of"])
if errors or any(x["status"]=="mismatch" for x in cross):raise ValueError(str(errors))
audit=load("audit.json");audit.update(metric_records=len(d["metrics"]),available_metric_records=sum(v["value"] is not None for v in d["metrics"].values()),annual_crosscheck_matches=len(cross),legacy_metric_records_recalculated=legacy_audit["metric_records_recalculated"],repaired_claims_accepted=sum(bool(x.get("accepted")) for x in repairs),method="same-model initial and repair review, deterministic metric sections; not independent assurance")
save("research.json",r);save("depth.json",d);save("crosscheck.json",cross);save("claim_repairs.json",repairs);save("audit.json",audit)
lines=[f"# {t} | V4 equity research | {next(iter(e.values()))['as_of']}"]
for k,claims in r.items():
 lines.append("## "+k.replace("_"," ").title());lines.extend("- ["+c["type"]+"] "+c["text"]+" "+" ".join("["+x+"]" for x in c["source_ids"]) for c in claims)
lines+=["## Deterministic metrics","| Metric | Value | Period | Sources |","|---|---:|---|---|"]
for k,v in d["metrics"].items():
 if k.startswith(t+"."):lines.append(f"| {k} | {v['value']} | {v['period']} | {', '.join(v['input_source_ids'])} |")
(p/"report.md").write_text("\n".join(lines),encoding="utf-8")
pages=render_v4(p);save("pdf_validation.json",{"pages":pages,"limit":10})
print(t,audit,pages,flush=True)
