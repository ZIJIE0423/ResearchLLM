import unittest,copy
from tools.v4box import DepthToolbox
from tools.depth import verify,annual_crosscheck,compute,market_comparison,parse_statements
from tools import snapshot,official
class DepthTests(unittest.TestCase):
    def setUp(self):
        self.b=DepthToolbox("MSFT","2026-12-03")
        self.b.get_fundamental_depth();self.d=self.b.ledger.result()
    def test_statement_reconciles(self):
        r=next(v for v in self.b.sources.values() if v["kind"]=="v4_statement" and v["ticker"]=="MSFT")
        rows=r["rows"];self.assertEqual(rows["long_debt"]["values"][0],31090000000)
        self.assertEqual(rows["assets"]["values"][0],rows["liabilities"]["values"][0]+rows["equity"]["values"][0])
        self.assertEqual(rows["shares"]["values"][0],7427000000)
    def test_quarter_cash_flow(self):
        m=self.d["metrics"];self.assertEqual(m["MSFT.quarter.fcf"]["value"],18633000000)
        self.assertAlmostEqual(m["MSFT.quarter.current_ratio"]["value"],186137/151968)
    def test_raw_and_metric_reconcile(self):
        self.assertEqual(verify(self.d,self.b.sources),[])
        d=copy.deepcopy(self.d);d["raw"]["MSFT.quarter.ocf.current"]["value"]+=1e9
        self.assertTrue(verify(d,self.b.sources))
        d=copy.deepcopy(self.d);d["metrics"]["MSFT.quarter.fcf"]["value"]+=1
        self.assertTrue(verify(d,self.b.sources))
    def test_annual_crosscheck(self):
        checks=annual_crosscheck(self.d,self.b.sources,self.b.as_of)
        self.assertEqual(len(checks),42);self.assertTrue(all(c["status"]=="match" for c in checks))
    def test_no_fake_book_value(self):
        self.assertFalse("NVDA.quarter.shares.current" in self.d["raw"])
        self.assertIsNone(compute("price_book",[150,None,1000000]))
    def test_aligned_benchmark(self):
        self.assertEqual(verify(self.d,self.b.sources),[])
        comp=self.d["tables"].get("market_comparison")
        if comp:self.assertLessEqual(comp["last_date"],self.b.as_of)
