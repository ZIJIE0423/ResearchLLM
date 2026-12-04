import json,os,time
from pathlib import Path
from urllib.request import Request,urlopen
from reporting.schemas import SECTIONS
from reporting.validator import validate

PROMPTS=Path(__file__).parent/"prompts"
class DeepSeekClient:
    """OpenAI-compatible chat client; credentials are injected per run, never via shared env mutation."""
    def __init__(self,api_key=None,base_url=None,model=None,timeout=90,max_retries=2,on_event=None):
        self.key=api_key or os.getenv("DEEPSEEK_API_KEY")
        self.model=model or os.getenv("DEEPSEEK_MODEL","deepseek-flash")
        self.base=(base_url or os.getenv("DEEPSEEK_BASE_URL","https://api.deepseek.com")).rstrip("/")
        self.timeout=timeout;self.max_retries=max_retries;self.on_event=on_event
        if not self.key: raise ValueError("DEEPSEEK_API_KEY missing")
    def emit(self,event):
        if self.on_event:self.on_event(event)
    def complete(self,messages,tools=None):
        body={"model":self.model,"messages":messages,"thinking":{"type":"disabled"}}
        if tools: body["tools"]=tools
        else: body["response_format"]={"type":"json_object"}
        self.emit({"type":"llm.started","message":"Model request started","details":{"model":self.model,"tool_count":len(tools or [])}})
        for attempt in range(self.max_retries+1):
            req=Request(self.base+"/chat/completions",data=json.dumps(body).encode(),headers={"Authorization":"Bearer "+self.key,"Content-Type":"application/json"})
            try:
                with urlopen(req,timeout=self.timeout) as res:msg=json.load(res)["choices"][0]["message"]
                self.emit({"type":"llm.finished","status":"completed","message":"Model response received","details":{"model":self.model,"tool_calls":[c.get("function",{}).get("name") for c in (msg.get("tool_calls") or [])],"attempt":attempt+1}})
                return msg
            except Exception as e:
                if attempt<self.max_retries:
                    self.emit({"type":"llm.retry","status":"running","message":"Model request failed; retrying","details":{"model":self.model,"attempt":attempt+1,"error":type(e).__name__}})
                    time.sleep(2**attempt)
                    continue
                self.emit({"type":"llm.failed","status":"failed","message":"Model request failed","details":{"model":self.model,"attempt":attempt+1,"error":type(e).__name__}})
                raise RuntimeError("DeepSeek request failed: "+type(e).__name__) from None
class ResearchAgent:
    def __init__(self,box,client=None,budget=12):
        self.box=box
        self.client=client
        self.budget=budget
        self.messages=[{"role":"system","content":(PROMPTS/"system.md").read_text()}]
        self.validation=[]
    def phase(self,prompt,tools=True):
        self.messages.append({"role":"user","content":prompt})
        for _ in range(self.budget):
            msg=self.client.complete(self.messages,self.box.schemas() if tools else None)
            clean={k:msg[k] for k in ("role","content","tool_calls") if k in msg}
            self.messages.append(clean)
            self.box.trace.append({"event":"model_response","tool_calls":[c.get("function",{}).get("name") for c in (msg.get("tool_calls") or [])]})
            print("Model tools:",self.box.trace[-1]["tool_calls"],flush=True)
            calls=msg.get("tool_calls") or []
            if not calls: return msg.get("content") or ""
            for call in calls:
                fn=call["function"]
                try: args=json.loads(fn["arguments"])
                except (ValueError,TypeError): args=None
                result=self.box.call(fn["name"],args)
                self.messages.append({"role":"tool","tool_call_id":call["id"],"content":json.dumps(result,ensure_ascii=False)})
        return "Tool round budget exhausted; proceed with available evidence and disclose gaps." if tools else ""
    def run(self):
        self.phase(f"Research {self.box.ticker}, as of {self.box.as_of}. "+(PROMPTS/"analysis.md").read_text())
        # Mandatory coverage guard as well as model-selected tools.
        if not self.box.demo and not self.box.snapshot_only and "official" not in self.box.refresh_attempts:
            self.box.call("refresh_data",{"category":"official"})
            official_results=self.box.call("read_official_announcements",{})
            self.messages.append({"role":"user","content":"Additional official evidence from application coverage guard: "+json.dumps(official_results)})
        # Ensure required calculations were attempted even if the model omitted them.
        for name in ("calculate_financial_ratios","calculate_risk_metrics"):
            if not any(k.startswith("financial." if name=="calculate_financial_ratios" else "risk.") for k in self.box.metrics): self.box.call(name,{})
        prompt=(PROMPTS/"report.md").read_text()+"\nSections: "+json.dumps(SECTIONS)+"\nEvidence IDs: "+json.dumps({k:{a:v.get(a) for a in ("kind","title","published_at","period_end","data_mode","summary")} for k,v in self.box.sources.items()})+"\nMetrics: "+json.dumps(self.box.metrics)+"\nCollection and coverage: "+json.dumps([t for t in self.box.trace if t.get("tool") in ("refresh_data","get_dataset_status","get_price_history")])
        raw=self.phase(prompt,False)
        for attempt in range(3):
            try: report=json.loads(raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()); errors=validate(report,self.box)
            except ValueError: report={}; errors=["Invalid JSON"]
            self.validation.append({"attempt":attempt,"errors":errors})
            if not errors: return report
            if attempt<2: raw=self.phase((PROMPTS/"review.md").read_text()+json.dumps(errors),False)
        raise RuntimeError("Report failed validation")
