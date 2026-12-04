import unittest,json
from tools.financial_metrics import calculate
from tools.risk_metrics import calculate as risk
from tools.evidence import Toolbox
from agent.research_agent import ResearchAgent
from reporting.schemas import SECTIONS
from reporting.validator import validate
class Tests(unittest.TestCase):
    def test_financial(self):
        result=calculate({"price":120,"ttm_eps":4,"ocf":100,"capex":-30,"revenue":0,"gross_profit":20})
        self.assertEqual(result["pe"],30);self.assertEqual(result["fcf"],70);self.assertIsNone(result["gross_margin"])
    def test_risk(self):
        self.assertAlmostEqual(risk([100,120,90,110])["max_drawdown"],.25)
    def test_tool_loop_and_revision(self):
        box=Toolbox("NVDA","2026-12-03",True)
        report={s:[{"type":"missing","text":"No data","source_ids":[]}] for s in SECTIONS}
        class Fake:
            def __init__(self): self.n=0
            def complete(self,messages,tools=None):
                self.n+=1
                if self.n==1: return {"role":"assistant","content":None,"tool_calls":[{"id":"test","type":"function","function":{"name":"calculate_financial_ratios","arguments":"{}"}}]}
                if self.n==2:
                    assert messages[-1]["tool_call_id"]=="test"
                    return {"role":"assistant","content":"Analysis completed"}
                return {"role":"assistant","content":json.dumps({} if self.n==3 else report)}
        agent=ResearchAgent(box,Fake())
        self.assertFalse(validate(agent.run(),box))
        self.assertTrue(agent.validation[0]["errors"])
        self.assertFalse(agent.validation[1]["errors"])
        self.assertEqual(box.metrics["financial.pe"]["value"],30)
    def test_invalid_citation(self):
        box=Toolbox("NVDA","2026-12-03",True)
        self.assertTrue(validate({"executive_summary":[{"type":"fact","text":"unsupported","source_ids":["BAD"]}]},box))
if __name__=="__main__":unittest.main()
