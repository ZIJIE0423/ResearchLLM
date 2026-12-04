import math

def valid(x):
    return isinstance(x, (int,float)) and not isinstance(x,bool) and math.isfinite(x)

def ratio(a,b):
    return a/b if valid(a) and valid(b) and b>0 else None

def calculate(f):
    g=f.get
    rev=g("revenue")
    ocf,capex=g("ocf"),g("capex")
    return {
        "revenue":rev,
        "revenue_growth":ratio(rev-g("previous_revenue"),g("previous_revenue")) if valid(rev) and valid(g("previous_revenue")) else None,
        "gross_margin":ratio(g("gross_profit"),rev),
        "net_margin":ratio(g("net_income"),rev),
        "eps":g("eps"),
        "pe":ratio(g("price"),g("ttm_eps")),
        "pb":ratio(g("price"),ratio(g("common_equity"),g("shares"))),
        "ocf":ocf,
        "capex":abs(capex) if valid(capex) else None,
        "fcf":ocf-abs(capex) if valid(ocf) and valid(capex) else None,
        "debt_equity":ratio(g("debt"),g("equity")),
        "current_ratio":ratio(g("current_assets"),g("current_liabilities"))
    }
