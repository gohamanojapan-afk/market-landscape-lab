import csv,math
import yfinance as yf
d=yf.Ticker("^N225").history(start="2026-11-01",end="2026-12-01",auto_adjust=False)
if d.empty:raise RuntimeError("No Nikkei prices returned")
with open("prices.csv","w") as f:
 w=csv.writer(f);w.writerow(["date","open","high","low","close"])
 for t,r in d.iterrows():
  v=[float(r[k]) for k in ["Open","High","Low","Close"]]
  if not all(math.isfinite(x) and x>0 for x in v):raise ValueError(str(t))
  w.writerow([t.strftime("%Y%m%d"),*v])
