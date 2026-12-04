from .evidence import Toolbox
from .depth import Ledger
class DepthToolbox(Toolbox):
    def get_fundamental_depth(self):
        if not hasattr(self,"ledger"):
            self.ledger=Ledger(self)
            peer=self.research_config.get("peer") or ("MSFT" if self.ticker=="NVDA" else "NVDA")
            if peer not in ("NVDA","MSFT") or peer==self.ticker:peer="MSFT" if self.ticker=="NVDA" else "NVDA"
            for ticker in dict.fromkeys((self.ticker,peer)):
                self.ledger.collect_company(ticker)
            self.ledger.collect_market()
        d=self.ledger.result()
        # Full lineage retained locally, concise numbers exposed to model.
        rows={k:{"value":v["value"],"unit":v["unit"],"period":v["period"],"source_ids":v["input_source_ids"],"notes":v["notes"]} for k,v in d["metrics"].items() if v["value"] is not None}
        comparison={k:v for k,v in d["tables"].get("market_comparison",{}).items() if k not in ("dates","stock_index","benchmark_index")}
        return {"metrics":rows,"market_comparison":comparison,"warnings":d["warnings"],"guidance":"Cross-company periods differ; CAPEX intensity is cash CAPEX/revenue, not all AI spending or supplier revenue. Approximate trailing P/E is not exact TTM; benchmark returns use common dates."}
    def registry(self):
        return {**super().registry(),"get_fundamental_depth":self.get_fundamental_depth}
