import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools.v4box import DepthToolbox
from tools import snapshot
from tools.depth import annual_ledger
from v4 import active_sections,apply_module_scope
from reporting.schemas import SECTIONS

class V4WorkspaceConfigTests(unittest.TestCase):
    def test_event_callback_and_disabled_source(self):
        events=[]
        box=DepthToolbox("NVDA","2026-12-03",snapshot_only=True,on_event=events.append,research_config={"data_sources":{"yahoo_finance":{"enabled":False}}})
        result=box.call("refresh_data",{"category":"prices"})
        # Snapshot mode is checked first; online refresh can never be fabricated.
        self.assertIn("error",result)
        self.assertEqual([e["type"] for e in events],["tool.started","tool.finished"])
        self.assertEqual(events[-1]["tool"],"refresh_data")
        self.assertIn("elapsed_seconds",box.trace[-1])

    def test_research_windows_change_real_inputs(self):
        annual=annual_ledger("NVDA","2026-12-03",annual_years=2)
        self.assertEqual(len(annual),2)
        year=snapshot.prices("NVDA","2026-12-03",window_days=365)
        month=snapshot.prices("NVDA","2026-12-03",window_days=30)
        self.assertLess(len(month["dates"]),len(year["dates"]))

    def test_module_scope_is_applied_without_dropping_schema(self):
        config={"modules":["valuation_analysis"]}
        self.assertIn("valuation_analysis",active_sections(config))
        self.assertNotIn("macro_analysis",active_sections(config))
        report={s:[{"type":"fact","text":"placeholder","source_ids":["S001"]}] for s in SECTIONS}
        scoped=apply_module_scope(report,config)
        self.assertEqual(scoped["macro_analysis"][0]["type"],"missing")
        self.assertIn("not requested",scoped["macro_analysis"][0]["text"])
        self.assertEqual(scoped["valuation_analysis"][0]["type"],"fact")

    def test_cache_fallback_can_disable_archive(self):
        box=DepthToolbox("NVDA","2026-12-03",research_config={"data_sources":{"yahoo_finance":{"enabled":True,"cache_fallback":False}}})
        self.assertFalse(box.cache_allowed("yahoo_finance"))
        self.assertTrue(box.source_enabled("yahoo_finance"))

    def test_workspace_upload_root_is_used_by_real_toolbox(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary)
            record={"ticker":"NVDA","title":"Workspace upload","url":"https://www.sec.gov/upload","published_at":"2026-12-01",
                    "period_end":"2026-10-31","period_type":"quarter","document_type":"10-Q","text":"Uploaded evidence"}
            (root/"NVDA.json").write_text(json.dumps([record]),encoding="utf-8")
            config={"filings_root":str(root),"data_sources":{"uploads":{"enabled":True},"sec_edgar":{"enabled":False},
                    "transcripts":{"enabled":False},"corporate_ir":{"enabled":False}}}
            box=DepthToolbox("NVDA","2026-12-03",snapshot_only=True,research_config=config)
            self.assertEqual([r["title"] for r in box.records],["Workspace upload"])

    def test_all_official_failures_emit_failed_source_event(self):
        events=[]
        config={"data_sources":{"corporate_ir":{"enabled":True,"cache_fallback":False}}}
        box=DepthToolbox("NVDA","2026-12-03",on_event=events.append,research_config=config)
        with patch("tools.evidence.official.collect",return_value={"documents":[],"failures":[{"error":"HTTP 403"}]}), \
             patch("tools.evidence.official.records",return_value=[]):
            result=box.call("refresh_data",{"category":"official"})
        self.assertIn("error",result)
        self.assertEqual(events[-1]["status"],"failed")

if __name__=="__main__":unittest.main()
