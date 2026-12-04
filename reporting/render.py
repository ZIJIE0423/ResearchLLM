from .schemas import SECTIONS
def render(result,box):
    lines=[f"# {'SYNTHETIC DEMO — NOT INVESTMENT RESEARCH' if box.demo else 'Academic equity research'}",f"{box.company['name']} ({box.ticker}) | As of {box.as_of} | {box.company['currency']}"]
    if not box.demo:
        lines.append("Data provenance: archived user-provided records and/or online cache; source accuracy requires independent review. Requested cutoff is not a guarantee of data freshness.")
        prices=[v["summary"] for v in box.sources.values() if v["kind"]=="prices"]
        if prices:lines.append(f"Price coverage: {prices[-1]['first_date']} to {prices[-1]['last_date']} ({prices[-1]['data_mode']}).")
    for section in SECTIONS:
        lines.extend(["","## "+section.replace("_"," ").title()])
        for claim in result.get(section,[]):
            lines.append(f"- [{claim['type']}] {claim['text']} "+ " ".join(f"[{s}]" for s in claim.get("source_ids",[])))
    lines.extend(["","## Python-calculated metrics","","| Metric | Value (raw ratio if applicable) | Evidence |","|---|---:|---|"])
    for k,v in box.metrics.items():
        val=v["value"]
        lines.append(f"| {k} | {val:.6g} | {', '.join(v['input_source_ids'])} |" if val is not None else f"| {k} | N/A | {', '.join(v['input_source_ids'])} |")
    lines+=["","## Sources"]
    for k,v in box.sources.items(): lines.append(f"- {k}: {v.get('title',v['kind'])} — {v.get('url','local')}; published: {v.get('published_at','not applicable')}; period: {v.get('period_end','n/a')}; retrieved: {v.get('retrieved_at','see evidence.json')}")
    lines+=["","Automated checks verify structure and citation IDs, not semantic support. Human review required."]
    return "\n".join(lines)+"\n"
