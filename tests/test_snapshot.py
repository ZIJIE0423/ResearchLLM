import unittest
from unittest.mock import patch
from tools import snapshot
from tools.evidence import Toolbox
class SnapshotTests(unittest.TestCase):
    def test_three_companies(self):
        for ticker,n in [("NVDA",6),("MSFT",5),("PLTR",5)]:
            with self.subTest(ticker=ticker):
                box=Toolbox(ticker,"2026-11-18",snapshot_only=True)
                self.assertEqual(len(box.records),n)
                self.assertEqual(box.get_price_history()["last_date"],"2026-11-17")
                self.assertEqual(box.get_financials()["period_type"],"annual")
                self.assertIsNotNone(box.calculate_financial_ratios()["financial.fcf"]["value"])
                self.assertIsNotNone(box.calculate_risk_metrics()["risk.max_drawdown"]["value"])
                self.assertTrue(box.search_local_evidence("revenue"))
    def test_no_network_for_snapshot(self):
        box=Toolbox("NVDA","2026-11-18",snapshot_only=True)
        with patch("tools.snapshot.refresh") as call:
            self.assertIn("error",box.refresh_data("prices"))
            call.assert_not_called()
        self.assertEqual(box.discover_remote_reports()["status"],"Online discovery disabled")
    def test_refresh_dispatch(self):
        box=Toolbox("NVDA","2026-11-18")
        with patch("tools.snapshot.refresh",return_value={"file":"prices_1d.csv"}) as call:
            self.assertIn("status",box.refresh_data("prices"))
            call.assert_called_once_with("NVDA","prices","2026-11-18")
            self.assertIn("error",box.refresh_data("prices"))
    def test_date_filter(self):
        self.assertTrue(all(f["filed"]<="2025-01-01" for f in snapshot.facts("NVDA","2025-01-01").values()))
        self.assertEqual(snapshot.documents("NVDA","2025-01-01"),[])
    def test_archived_price_integrity(self):
        p=snapshot.prices("NVDA","2026-11-18")
        self.assertEqual(p["dates"][-1],"2026-11-17")
        self.assertEqual(len(p["dates"]),len(p["adjusted_close"]))
if __name__=="__main__":unittest.main()
