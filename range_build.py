import datetime as dt,json,csv,math
from pathlib import Path
from collect import parse
import yfinance as yf
R=Path(__file__).resolve().parent
start=dt.date(2026,9,1);end=dt.date(2026,12,4)
holidays={dt.date(2026,m,d) for m,d in [(9,21),(9,22),(9,23),(10,12),(11,3),(11,23)]}
days=[start+dt.timedelta(days=i) for i in range((end-start).days+1)]
dates=[d.strftime('%Y%m%d') for d in days if d.weekday()<5 and d not in holidays]
baseline=['20260831']+dates[:-1]
D={}
for d in baseline:
 p=R/'raw'/f'Daily_Report_OSE_{d}.zip'
 if p.exists():D[d]=parse(p)
missing=sorted(set(baseline)-set(D))
if missing:raise RuntimeError(f'Missing OI: {missing}')
df=yf.Ticker('^N225').history(start=str(start),end=str(end+dt.timedelta(days=1)),auto_adjust=False)
P={t.strftime('%Y%m%d'):[float(row[k]) for k in ['Open','High','Low','Close']] for t,row in df.iterrows()}
if set(P)!=set(dates):raise RuntimeError(f'OHLC coverage mismatch: {set(dates)-set(P)}, {set(P)-set(dates)}')
for d,(o,h,l,c) in P.items():
 if not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:raise ValueError(d)
(R/'oi.json').write_text(json.dumps(D,separators=(',',':')))
with (R/'prices.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['date','open','high','low','close']);w.writerows([d,*P[d]] for d in dates)
t=(R/'template.html').read_text()
for a,b in {'__DATA__':json.dumps(D,separators=(',',':')),'__DATES__':json.dumps(baseline+[dates[-1]]),'__PRICES__':json.dumps([P[d] for d in dates]),'__MAX__':str(len(dates)-1)}.items():t=t.replace(a,b)
(R/'index.html').write_text(t)
print('Built',len(dates),'sessions')
