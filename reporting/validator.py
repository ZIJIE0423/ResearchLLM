from .schemas import SECTIONS
def validate(report,box):
    errors=[]
    if not isinstance(report,dict): return ["Report must be an object"]
    for section in SECTIONS:
        claims=report.get(section)
        if not isinstance(claims,list) or not claims:
            errors.append(f"{section}: missing claims"); continue
        for claim in claims:
            if not isinstance(claim,dict): errors.append(f"{section}: invalid claim");continue
            kind=claim.get("type")
            ids=claim.get("source_ids",[])
            if not isinstance(ids,list) or any(not isinstance(i,str) or i not in box.sources for i in ids):
                errors.append(f"{section}: unknown source")
            if kind not in ("fact","inference","assumption","missing"):
                errors.append(f"{section}: invalid claim type")
            if kind in ("fact","inference") and not ids: errors.append(f"{section}: unsupported claim")
            if not isinstance(claim.get("text"),str) or not claim["text"].strip(): errors.append(f"{section}: missing text")
    return errors
