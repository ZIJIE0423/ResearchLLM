import unittest,json,tempfile
from pathlib import Path
from tools.evidence import Toolbox
from reporting.audit import reconcile,valuation,quarterly
from reporting.schemas import SECTIONS
class AuditTests(unittest.TestCase):
    def setUp(self):
        self.box=Toolbox("NVDA","2026-11-18",snapshot_only=True)
        self.box.calculate_financial_ratios()
        self.box.calculate_risk_metrics()
        self.box.get_market_context("estimates")
        self.box.get_financial_facts("revenue_q")
        self.report={k:[{"type":"missing","text":"No qualitative evidence in this unit test","source_ids":[]}] for k in SECTIONS}
        valuation(self.box.sources,self.box.metrics)
        quarterly(self.box.sources,self.box.metrics)
    def test_reconcile(self):
        audit=reconcile(self.report,self.box.sources,self.box.metrics)
        self.assertEqual(audit["status"],"pass")
        self.assertGreater(audit["metric_records_recalculated"],20)
    def test_tampered_metric_fails(self):
        self.box.metrics["financial.fcf"]["value"]+=1000000000
        self.assertEqual(reconcile(self.report,self.box.sources,self.box.metrics)["status"],"fail")
    def test_future_evidence_fails(self):
        next(iter(self.box.sources.values()))["published_at"]="2030-01-01"
        self.assertEqual(reconcile(self.report,self.box.sources,self.box.metrics)["status"],"fail")
