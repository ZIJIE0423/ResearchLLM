"""Create print-ready A4 equity reports from the actual run artifacts."""
import json, re, sys, math
from pathlib import Path
from datetime import date
from xml.sax.saxutils import escape
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,PageBreak,Image,KeepTogether
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing,Line,PolyLine,String,Rect
from pypdf import PdfReader

NAVY=colors.HexColor("#152E4A"); BLUE=colors.HexColor("#246B9A"); GREY=colors.HexColor("#526477"); LIGHT=colors.HexColor("#EAF1F6")
def load(path):return json.loads(path.read_text(encoding="utf-8"))
def safe(x):return escape(str(x or "")).replace("\n"," ")
def fmt(k,v):
    if v is None:return "N/A"
    name=k.split(".")[-1]
    if name in ("revenue_growth","gross_margin","net_margin","total_return","annual_volatility","max_drawdown","var95","cvar95"):return f"{v*100:,.2f}%"
    if name in ("pe","pb","debt_equity","current_ratio","sharpe") or name.endswith("multiple"):return f"{v:,.2f}x"
    if name in ("eps","close"):return f"{v:,.2f}"
    if abs(v)>=1e9:return f"{v/1e9:,.2f} bn"
    if abs(v)>=1e6:return f"{v/1e6:,.2f} mn"
    return f"{v:,.2f}"
def plot(prices):
    values=prices.get("adjusted_close",[]); dates=prices.get("dates",[])
    if len(values)<3:return None
    d=Drawing(480,150); x0,y0,w,h=44,27,420,105
    mn,mx=min(values),max(values)
    if mn==mx:mx=mn+1
    for i in range(5):
        y=y0+i*h/4; v=mn+i*(mx-mn)/4
        d.add(Line(x0,y,x0+w,y,strokeColor=colors.HexColor("#D9E3EB"),strokeWidth=.6))
        d.add(String(x0-5,y-2,f"{v:.0f}",fontSize=8,textAnchor="end",fillColor=GREY))
    points=[]
    for i,v in enumerate(values):points.extend([x0+i*w/(len(values)-1),y0+(v-mn)*h/(mx-mn)])
    d.add(PolyLine(points,strokeColor=BLUE,strokeWidth=1.7))
    d.add(String(x0,10,dates[0],fontSize=8,fillColor=GREY));d.add(String(x0+w,10,dates[-1],fontSize=8,textAnchor="end",fillColor=GREY))
    return d
def render_pdf(run,out=None):
    run=Path(run); report=load(run/"research.json"); evidence=load(run/"evidence.json"); metrics=load(run/"metrics.json"); val=load(run/"validation.json")
    if not evidence:raise ValueError("No evidence")
    first=next(iter(evidence.values())); ticker=first["ticker"]; cutoff=first["as_of"]
    synthetic=bool(first.get("synthetic"))
    out=Path(out or run/f"{ticker}_Equity_Research.pdf")
    ss=getSampleStyleSheet()
    styles={
      "title":ParagraphStyle("t",fontName="Helvetica-Bold",fontSize=30,leading=34,textColor=NAVY,spaceAfter=6),
      "h1":ParagraphStyle("h",fontName="Helvetica-Bold",fontSize=17,leading=20,textColor=NAVY,spaceAfter=9),
      "h2":ParagraphStyle("h2",fontName="Helvetica-Bold",fontSize=11.5,leading=14,textColor=BLUE,spaceBefore=8,spaceAfter=4,keepWithNext=True),
      "body":ParagraphStyle("b",fontName="Helvetica",fontSize=9.5,leading=13.2,textColor=NAVY,spaceAfter=5),
      "small":ParagraphStyle("s",fontName="Helvetica",fontSize=7.6,leading=10,textColor=GREY,spaceAfter=4),
      "cell":ParagraphStyle("c",fontName="Helvetica",fontSize=8.5,leading=11,textColor=NAVY),
      "th":ParagraphStyle("th",fontName="Helvetica-Bold",fontSize=8.5,leading=11,textColor=colors.white)
    }
    story=[]
    def para(text,kind="body"):story.append(Paragraph(text,styles[kind]))
    def heading(n,title):para(f"{n:02d}  {title}","h1")
    def section(key,label):
        para(label,"h2")
        for claim in report.get(key,[]):
            ids=", ".join(claim.get("source_ids",[]))
            entry=f'<font color="#526477"><b>{safe(claim["type"].upper())}</b></font>  {safe(claim["text"])}'
            if ids:entry+=f' <font color="#246B9A">[{safe(ids)}]</font>'
            para(entry)
    def table(rows,widths):
        data=[[Paragraph(safe(x),styles["th" if i==0 else "cell"]) for x in row] for i,row in enumerate(rows)]
        t=Table(data,colWidths=widths,repeatRows=1,hAlign="LEFT")
        t.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),NAVY),("VALIGN",(0,0),(-1,-1),"TOP"),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,LIGHT]),("BOTTOMPADDING",(0,0),(-1,-1),4),("TOPPADDING",(0,0),(-1,-1),4),("LINEBELOW",(0,0),(-1,0),.5,BLUE)])); story.append(t)
    para("ELEC7082  /  EQUITY RESEARCH","small");para(ticker,"title");para(f"Research as of {cutoff}  |  {'SYNTHETIC DEMO' if synthetic else 'Academic research draft'}","body")
    para("Single-agent research workflow | Source-linked facts | Deterministic Python calculations","small")
    prices=[(k,v) for k,v in evidence.items() if v.get("kind")=="prices"]
    financial=[(k,v) for k,v in evidence.items() if v.get("kind")=="financials"]
    coverage=[["Data stream","Actual coverage","Evidence"]]
    if prices:
        k,v=prices[-1]; q=v["summary"];coverage.append(["Market data",f"{q['first_date']} to {q['last_date']} ({q['data_mode']})",k])
    if financial:
        k,v=financial[-1];coverage.append(["Annual financials",f"Period end {v.get('period_end')}; filed {v.get('published_at')}",k])
    latest=max((v.get("published_at") or "" for v in evidence.values() if v.get("kind") in ("filing","official")),default="")
    coverage.append(["Document evidence",f"Latest retrieved publication cited/available: {latest or 'N/A'}","References"])
    table(coverage,[105,295,80]);story.append(Spacer(1,8));section("executive_summary","Executive summary")
    para("Scope: this is a course research report, not investment advice. Coverage dates vary by source. Report structure and source IDs are automatically checked; semantic and external factual verification is not complete.","small")
    story.append(PageBreak())
    heading(2,"Macro, industry & company")
    for key,label in [("macro_analysis","Macro environment"),("industry_analysis","Industry and competition"),("company_analysis","Business and operating drivers")]:section(key,label)
    story.append(PageBreak())
    heading(3,"Financial performance & valuation")
    rows=[["Metric","Value","Source IDs"]]
    for k,v in metrics.items():
        if k.startswith(("financial.","valuation.")):rows.append([k.split(".")[-1].replace("_"," ").title(),fmt(k,v["value"]),", ".join(v["input_source_ids"])])
    if len(rows)>1:table(rows,[200,120,160])
    para("Annual period unless otherwise stated. Consensus multiples use the latest close and dated third-party normalized EPS, not trailing GAAP P/E. Currency amounts in issuer currency; EPS is per share. N/A = unavailable / incompatible inputs. FCF = OCF minus positive CAPEX; margins = profit / revenue.","small")
    section("financial_analysis","Financial interpretation");section("valuation_analysis","Valuation")
    story.append(PageBreak())
    heading(4,"Quarterly financial trend")
    qrows=[]
    for k,v in evidence.items():
        if v.get("kind")=="financial_fact" and ".revenue_q." in v.get("title",""):
            qrows.append((v["period_end"],v["value"],k))
    qmetric=metrics.get("quarter.revenue")
    if qmetric:
        k=qmetric["input_source_ids"][0];v=evidence[k]
        if not any(d==v.get("period_end") for d,_,_ in qrows):
            qrows.append((v["period_end"],qmetric["value"],k))
    qrows.sort()
    if qrows:
        d=Drawing(480,180); maxv=max(v for _,v,_ in qrows);w=425/len(qrows)
        for i,(dt,v,k) in enumerate(qrows):
            x=37+i*w; ht=v/maxv*120
            d.add(Rect(x,34,w-8,ht,fillColor=BLUE if i<len(qrows)-1 else NAVY,strokeColor=None))
            d.add(String(x+(w-8)/2,39+ht,f"{v/1e9:.1f}",fontSize=7.5,textAnchor="middle",fillColor=NAVY))
            d.add(String(x+(w-8)/2,22,dt[2:7],fontSize=7,textAnchor="middle",fillColor=GREY))
        d.add(String(37,163,"Quarterly revenue (USD billions)",fontSize=10,fillColor=NAVY))
        story.append(d)
        table([["Quarter end","Revenue (USD bn)","Source ID"]]+[[dt,f"{v/1e9:.2f}",k] for dt,v,k in qrows],[180,170,130])
        para("Bars represent disclosed single-quarter observations; missing quarters (including fiscal Q4) are not interpolated. Dates are not uniformly spaced.","small")
    else:para("Quarterly trend data not retrieved.","body")
    rows=[["Latest quarterly data","Value","Source / period"]]
    for k,v in metrics.items():
        if k.startswith("quarter."):rows.append([k.split(".")[-1].replace("_"," ").title(),fmt(k,v["value"]),", ".join(v["input_source_ids"])+"; "+v["notes"]])
    if len(rows)>1:table(rows,[150,100,230])
    story.append(PageBreak())
    heading(5,"Market and risk")
    if prices:
        k,v=prices[-1]; chart=plot(v)
        if chart:para("Adjusted closing price (vendor series)","h2");story.append(chart);para(f"Source [{k}] | {safe(v.get('url'))}","small")
    rows=[["Risk / market metric","Value","Source IDs"]]
    for k,v in metrics.items():
        if k.startswith("risk."):rows.append([k.split(".")[-1].replace("_"," ").title(),fmt(k,v["value"]),", ".join(v["input_source_ids"])])
    if len(rows)>1:table(rows,[200,120,160])
    para("Daily simple returns from adjusted prices; 252-day annualization; drawdown measured as a positive peak-to-trough loss; historical VaR/CVaR are loss-tail metrics, not forecasts. Sharpe unavailable without a matching risk-free rate.","small")
    section("historical_market_risk","Risk interpretation");section("recent_events","Recent events")
    story.append(PageBreak())
    heading(6,"Outlook, scenarios & limitations")
    for key,label in [("management_guidance","Management guidance"),("future_outlook","Future outlook"),("bull_case","Bull case (conditional)"),("bear_case","Bear case (conditional)"),("key_risks","Key risks"),("missing_data","Data gaps and limitations")]:section(key,label)
    story.append(PageBreak())
    heading(7,"References and audit trail")
    used={i for claims in report.values() if isinstance(claims,list) for c in claims if isinstance(c,dict) for i in c.get("source_ids",[])}
    used.update(i for v in metrics.values() for i in v.get("input_source_ids",[]))
    used.update(k for _,_,k in qrows)
    grouped={}
    for k,v in evidence.items():
        if k not in used:continue
        url=v.get("url") or "Local fixture"
        key=(url,v.get("published_at") if v.get("kind") not in ("financial_fact","financials") else None)
        item=grouped.setdefault(key,{"ids":[],"name":v.get("title",v.get("kind")),"dates":set()})
        item["ids"].append(k)
        if v.get("published_at"):item["dates"].add(str(v["published_at"]))
    for (url,_),v in grouped.items():
        para(f"<b>{safe(v['name'])}</b>  [{safe(', '.join(v['ids']))}]","body")
        para(f"{safe(url)} | Published/filing dates: {safe(', '.join(sorted(v['dates'])) or 'see evidence.json')}","small")
    para("Reproducibility: research.json, evidence.json, metrics.json, tool_trace.json and validation.json preserve the complete IDs, input values and calculation lineage. Source records may contain multiple claims and dates; consult the exact ID in evidence.json.","small")
    audit=load(run/"audit.json") if (run/"audit.json").exists() else {}
    para(f"Formula reconciliation: {audit.get('status','not run')}; metric records checked: {audit.get('metric_records_recalculated','N/A')}.","small")
    para(f"Structural validation attempts: {len(val)}. Final structural errors: {len(val[-1].get('errors',[])) if val else 'N/A'}. Human review is still required.","small")
    def footer(c,doc):
        c.setStrokeColor(colors.HexColor("#C9D7E2"));c.line(40,34,A4[0]-40,34)
        c.setFillColor(GREY);c.setFont("Helvetica",8);c.drawString(40,22,f"ELEC7082 | {ticker} | {cutoff}");c.drawRightString(A4[0]-40,22,f"Page {doc.page}")
    SimpleDocTemplate(str(out),pagesize=A4,leftMargin=57,rightMargin=57,topMargin=40,bottomMargin=46,title=f"{ticker} Equity Research",author="ELEC7082 Research Agent").build(story,onFirstPage=footer,onLaterPages=footer)
    pages=len(PdfReader(str(out)).pages)
    if pages>10:raise ValueError(f"PDF exceeds ten-page limit: {pages}")
    return pages
if __name__=="__main__": print("PDF pages:",render_pdf(sys.argv[1]))
