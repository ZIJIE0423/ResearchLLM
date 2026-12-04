"""V4 PDF: compact print-ready tables with dated statement fields and source IDs."""
from pathlib import Path
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.graphics.shapes import Drawing,Line,PolyLine,String
from pypdf import PdfReader
from .pdf import load,safe,NAVY,BLUE,GREY,LIGHT
from tools.depth import insights

def render_v4(run):
    run=Path(run); r=load(run/"research.json"); e=load(run/"evidence.json"); d=load(run/"depth.json"); audit=load(run/"audit.json"); legacy=load(run/"metrics.json")
    first=next(iter(e.values()));t=run.name;peer="MSFT" if t=="NVDA" else "NVDA";asof=first["as_of"];m=d["metrics"];tables=d["tables"];q=t+".quarter."
    styles={
        "title":ParagraphStyle("title",fontName="Helvetica-Bold",fontSize=29,leading=32,textColor=NAVY,spaceAfter=8),
        "h1":ParagraphStyle("h1",fontName="Helvetica-Bold",fontSize=17,leading=20,textColor=NAVY,spaceAfter=9),
        "h2":ParagraphStyle("h2",fontName="Helvetica-Bold",fontSize=11.8,leading=14,textColor=BLUE,spaceBefore=8,spaceAfter=4,keepWithNext=True),
        "body":ParagraphStyle("body",fontName="Helvetica",fontSize=9.5,leading=13,textColor=NAVY,spaceAfter=4),
        "small":ParagraphStyle("small",fontName="Helvetica",fontSize=7.5,leading=9.4,textColor=GREY,spaceAfter=3),
        "cell":ParagraphStyle("cell",fontName="Helvetica",fontSize=8.4,leading=10.4,textColor=NAVY),
        "head":ParagraphStyle("head",fontName="Helvetica-Bold",fontSize=8.4,leading=10.4,textColor=colors.white),
    }
    story=[];used=set()
    def para(s,kind="body"):story.append(Paragraph(s,styles[kind]))
    def page(n,title):story.append(PageBreak());para(f"{n:02d}  {title}","h1")
    def table(rows,widths):
        obj=Table([[Paragraph(safe(s),styles["head" if i==0 else "cell"]) for s in row] for i,row in enumerate(rows)],colWidths=widths,hAlign="LEFT",repeatRows=1)
        obj.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,LIGHT]),("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),3),("BOTTOMPADDING",(0,0),(-1,-1),3)]));story.append(obj)
    def claim_section(key,title):
        para(title,"h2")
        for c in r[key]:
            ids=c["source_ids"];used.update(ids)
            para(f'<font color="#526477"><b>{safe(c["type"].upper())}</b></font> {safe(c["text"])} '+(f'<font color="#246B9A">[{safe(", ".join(ids))}]</font>' if ids else ""))
    def fmt(v,unit):
        if v is None:return "N/A"
        if unit=="ratio":return f"{v*100:,.2f}%"
        if unit=="pp":return f"{v*100:+.2f} pp"
        if unit=="multiple":return f"{v:,.2f}x"
        if unit=="USD/share":return f"${v:,.2f}"
        if unit in ("USD","shares"):return f"{v/1e9:,.2f}"
        return f"{v:,.2f}"
    def value(key):
        x=m.get(key,{})
        used.update(x.get("input_source_ids",[]));return fmt(x.get("value"),x.get("unit"))
    def sid(key):
        ids=m.get(key,{}).get("input_source_ids",[]);used.update(ids);return ", ".join(ids) or "—"
    def label(k):return k.replace("_"," ").title()
    def metric_table(keys):
        table([["Metric","Value","Evidence"]]+[[label(k.split(".")[-1]),value(k),sid(k)] for k in keys],[240,105,135])
    ends=tables.get(t+"_annual",[]);qe=tables.get(t+"_quarter","N/A")
    para("ELEC7082 | EQUITY RESEARCH | V4","small");para(t,"title");para(f"{'NVIDIA' if t=='NVDA' else 'Microsoft'} | Research cutoff {asof}")
    para("Evidence-led financial analysis | Single DeepSeek agent | Deterministic Python calculations","small")
    current=ends[-1] if ends else "N/A";p=t+".annual."+current+"."
    table([["Data stream","Actual period / coverage"],["Annual statements",", ".join(ends)],["Latest structured quarterly statements",qe],["Market observations",tables.get("market_comparison",{}).get("last_date","unavailable")],["Primary-source scope","Targeted official archive and filings; not exhaustive; no price forecast"]],[190,290])
    claim_section("executive_summary","Executive summary")
    claim_section("macro_analysis","Macro and market context")
    para("Academic analysis, not trading advice. All financial amounts are USD billions unless otherwise noted; GAAP unless explicitly identified. Reported figures retain issuer fiscal dates. Source IDs resolve to evidence.json; raw rows and formulas are in depth.json.","small")
    page(2,f"{len(ends)}-year financial performance" if ends else "Annual financial performance")
    rows=[["Metric"]+ends+["Evidence"]]
    for k in ("revenue","revenue_growth","gross_profit","gross_margin","operating_income","operating_margin","net_income","net_margin","eps","ocf","capex","fcf","fcf_margin","capex_intensity","cash_conversion","assets","equity","roe","roa"):
        keys=[f"{t}.annual.{y}.{k}" for y in ends]
        rows.append([label(k),*[value(x) for x in keys],", ".join(dict.fromkeys(y for x in keys for y in sid(x).split(", ") if y!="—"))])
    table(rows,[148]+[78]*len(ends)+[98])
    para("Cash conversion = OCF / net income (displayed as percentage); FCF = OCF minus cash CAPEX. Historical registry may contain restatements: published dates are preserved and as-of filtering applied. Cash CAPEX may exclude lease-financed equipment and differs by issuer.","small")
    claim_section("financial_analysis","Financial interpretation")
    para("Cross-metric observations (calculated, not forecast)","h2")
    for obs in insights(d,t):
        used.update(obs["source_ids"])
        para(safe(obs["text"])+" ["+safe(", ".join(obs["source_ids"]))+"]")
    page(3,"Latest quarterly results and cash quality")
    rows=[["Metric","Latest quarter","Prior-year quarter","YoY / pp","Source"]]
    for k in ("revenue","gross_profit","operating_income","net_income","eps","ocf","capex"):
        # identical cited statement row; prior amounts directly from raw cells
        raw=d["raw"].get(q+k+".prior_year",{});v=fmt(raw.get("value"),raw.get("unit"))
        rows.append([label(k),value(q+k),v,value(q+k+"_yoy"),sid(q+k)])
    for k in ("gross_margin","operating_margin","net_margin","capex_intensity","cash_conversion","fcf_margin"):
        rows.append([label(k),value(q+k),value(q+k+"_prior"),value(q+k+"_delta_pp"),sid(q+k)])
    rows.append(["Free cash flow",value(q+"fcf"),value(q+"fcf_prior"),value(q+"fcf_yoy"),sid(q+"fcf")])
    table(rows,[155,84,91,69,81]);para(f"Current quarter ended {qe}. Year-over-year uses the comparable prior-year period in the same issuer statement. Cash CAPEX is positive; issuer-adjusted non-GAAP FCF is not substituted.","small")
    para("Quarterly revenue observations","h2")
    hist=[]
    for dt in tables.get(t+"_quarter_history",[]):
        k=f"{t}.history.{dt}.revenue";v=m.get(k,{}).get("value")
        if v is not None and dt!=qe:hist.append((dt,v,sid(k)))
    if m.get(q+"revenue",{}).get("value") is not None:hist.append((qe,m[q+"revenue"]["value"],sid(q+"revenue")))
    if hist:
        # compact trend table; gaps visible, never interpolated
        table([["Quarter end","Revenue","Source"]]+[[dt,f"{v/1e9:.2f}",ids] for dt,v,ids in hist],[170,170,140])
    para("Only observed single-quarter periods are shown; fiscal Q4 gaps are not interpolated.","small")
    para("TTM cash flow and operating performance","h2")
    metric_table([t+".ttm."+k for k in ("revenue","operating_income","ocf","capex","fcf")])
    para("TTM flows = FY + current YTD - comparable prior YTD; cash CAPEX definition.","small")
    page(4,"Balance sheet and valuation")
    metric_table([q+k for k in ("assets","liabilities","equity","cash","short_investments","current_assets","current_liabilities","receivables","inventory","debt","current_ratio","current_ratio_prior","debt_equity","receivables_growth_since_fy","inventory_growth_since_fy")])
    para("Debt comprises disclosed current and non-current debt lines, excluding leases. Receivables/inventory changes compare quarter-end with prior fiscal-year end, not YoY.","small")
    para("Valuation at the captured last close","h2")
    metric_table([t+".valuation."+k for k in ("approx_ttm_eps","approx_trailing_pe","pb","ttm_fcf_yield")])
    para("Trailing EPS is approximate: latest annual diluted EPS + current YTD diluted EPS - comparable prior YTD diluted EPS. Weighted share counts differ, so this is not exact TTM EPS. Book value and FCF yield require actual period-end common shares, not diluted weighted shares. TTM flows = FY + current YTD - prior YTD. Cash FCF definitions may differ; shares are latest disclosed, not as-of exact.","small")
    # dated consensus values, not an exact forward estimate
    vals=[(k,v) for k,v in legacy.items() if k.startswith("valuation.")]
    if vals:
        for _,v in vals:used.update(v["input_source_ids"])
        table([["Dated consensus multiple","Value","Evidence"]]+[[label(k.split(".")[-1]),fmt(v["value"],"multiple"),", ".join(v["input_source_ids"])] for k,v in vals],[240,105,135])
        para("Consensus observations are dated vendor estimates, not current GAAP forecasts. See source date in references; do not assume updated consensus.","small")
    claim_section("valuation_analysis","Valuation interpretation")
    page(5,"Market performance and risk")
    comp=tables.get("market_comparison",{})
    if comp:
        used.update(comp["source_ids"]);ds=comp["dates"];a=comp["stock_index"];b=comp["benchmark_index"];lo=min(a+b);hi=max(a+b);hi=max(hi,lo+1);draw=Drawing(480,170)
        for i in range(5):
            y=30+i*110/4;draw.add(Line(44,y,465,y,strokeColor=LIGHT));draw.add(String(39,y-2,f"{lo+(hi-lo)*i/4:.0f}",textAnchor="end",fontSize=8,fillColor=GREY))
        for series,col in [(a,BLUE),(b,colors.HexColor("#64748B"))]:
            pts=[]
            for i,v in enumerate(series):pts.extend([44+421*i/(len(series)-1),30+(v-lo)*110/(hi-lo)])
            draw.add(PolyLine(pts,strokeColor=col,strokeWidth=1.6))
        draw.add(String(45,151,t+" (blue) / SPY (grey), rebased to 100",fontSize=9,fillColor=NAVY));draw.add(String(44,12,ds[0],fontSize=8));draw.add(String(465,12,ds[-1],fontSize=8,textAnchor="end"));story.append(draw)
        rows=[["Common-date benchmark","Value","Evidence"]]
        for k in ("stock_total_return","benchmark_total_return","excess_return","beta","correlation","tracking_error"):
            rows.append([label(k),fmt(comp[k],"multiple" if k=="beta" else "ratio" if k not in ("correlation",) else ""),", ".join(comp["source_ids"])])
        table(rows,[240,105,135])
        para("Beta = covariance(stock, SPY daily returns) / variance(SPY). Adjusted closes; common date observations. Benchmark excess return is arithmetic total-return difference, not alpha.","small")
    risk=[(k,v) for k,v in legacy.items() if k.startswith("risk.")]
    for _,v in risk:used.update(v["input_source_ids"])
    table([["Historical risk","Value","Evidence"]]+[[label(k.split(".")[-1]),fmt(v["value"],v["unit"]),", ".join(v["input_source_ids"])] for k,v in risk],[240,105,135])
    para("Historical VaR/CVaR are one-day loss measures (95%); annualized volatility uses 252 trading days. Not forecasts. Missing risk-free series means Sharpe is unavailable.","small")
    claim_section("historical_market_risk","Market interpretation")
    page(6,"Industry transmission and business economics")
    claim_section("industry_analysis","Industry / competition")
    claim_section("company_analysis","Business drivers")
    para("Cross-company evidence (different fiscal calendars)","h2")
    peer_end=tables.get(peer+"_annual",["N/A"])[-1];peer_q=tables.get(peer+"_quarter","N/A")
    rows=[["Comparison",f"{t} {current}",f"{peer} {peer_end}","Source"]]
    for k in ("revenue","operating_margin","net_margin","capex","capex_intensity","fcf","fcf_margin","cash_conversion"):
        x=t+".annual."+current+"."+k;y=peer+".annual."+peer_end+"."+k
        rows.append([label(k),value(x),value(y),sid(x)+", "+sid(y)])
    table(rows,[190,105,105,80])
    para(f"These are issuer fiscal-year results, not calendar-aligned. Latest quarterly dates: {t} {qe}; {peer} {peer_q}. CAPEX is cash expenditure; it is not supplier-specific spending or a direct measure of the customer's purchases from NVIDIA.","small")
    page(7,"Recent developments and management")
    for k,title in [("recent_events","Recent developments"),("management_guidance","Guidance and interpretation"),("future_outlook","Monitoring indicators")]:claim_section(k,title)
    page(8,"Research thesis and risk conditions")
    for k,title in [("bull_case","Positive conditions"),("bear_case","Contrary conditions"),("key_risks","Key risks and falsification")]:claim_section(k,title)
    page(9,"Evidence quality, limitations and references")
    claim_section("missing_data","Remaining data gaps")
    para("Automated controls","h2")
    c=audit["semantic_screen"]
    table([["Check","Result"],["Deterministic raw-row lineage / formulas",f"{audit['status']}; {audit['metric_records']} metric records (both companies)"],["Annual XBRL vs archived 10-K rows",f"{audit.get('annual_crosscheck_matches',0)} matched; cross-format, not live independent audit"],["Claim screening (same model)",f"Supported {c['supported']}; partial {c['partial']}; unsupported {c['unsupported']}; unreviewed {c['unreviewed']}; N/A {c['not_applicable']}"],["Repair review",f"{audit.get('repaired_claims_accepted',0)} revised claims accepted; others narrowed or omitted"],["Treatment","Same-model review, deterministic sections and editorial guardrails; no independent assurance"]],[220,260])
    for w in d["warnings"]:para(safe(w),"small")
    para("References (all cited data and statements)","h2")
    grouped={}
    for k,v in e.items():
        if k not in used:continue
        item=grouped.setdefault(v.get("url","local"),{"ids":[],"titles":set(),"dates":set()})
        item["ids"].append(k);item["titles"].add(v.get("title",v["kind"]))
        if v.get("published_at"):item["dates"].add(v["published_at"])
    for url,obj in grouped.items():
        para(f"<b>{safe(', '.join(obj['ids']))}</b> | {safe(next(iter(sorted(obj['titles']))))}","small")
        para(f"{safe(url)} | {safe(', '.join(sorted(obj['dates'])) or 'see source metadata')}","small")
    para("Run files: depth.json (raw statement rows, formula operands, periods); evidence.json (source URLs, publication dates, excerpts); claim_review.json (review flags); research_before_review.json; tool_trace.json and audit.json. This is a research aid, not independent audit assurance.","small")
    def footer(c,doc):
        c.setStrokeColor(LIGHT);c.line(40,34,A4[0]-40,34);c.setFillColor(GREY);c.setFont("Helvetica",8);c.drawString(40,22,f"ELEC7082 | {t} | {asof}");c.drawRightString(A4[0]-40,22,f"Page {doc.page}")
    out=run/f"{t}_Equity_Research_V4.pdf"
    SimpleDocTemplate(str(out),pagesize=A4,leftMargin=57,rightMargin=57,topMargin=39,bottomMargin=46,title=f"{t} Equity Research V4").build(story,onFirstPage=footer,onLaterPages=footer)
    pages=len(PdfReader(out).pages)
    if pages>10:raise ValueError(f"Page limit exceeded: {pages}")
    return pages
