import math,statistics

def calculate(prices):
    if len(prices)<3 or any(not math.isfinite(p) or p<=0 for p in prices):
        raise ValueError("At least three finite positive adjusted closes required")
    returns=[b/a-1 for a,b in zip(prices,prices[1:])]
    peak=prices[0]
    mdd=0
    for p in prices:
        peak=max(peak,p)
        mdd=max(mdd,1-p/peak)
    losses=sorted((-r for r in returns),reverse=True)
    k=max(1,math.ceil(.05*len(losses)))
    return {"total_return":prices[-1]/prices[0]-1,
            "annual_volatility":statistics.stdev(returns)*math.sqrt(252),
            "max_drawdown":mdd,"var95":losses[k-1],
            "cvar95":statistics.mean(losses[:k]),"sharpe":None}
