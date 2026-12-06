import csv,json,datetime,math
from pathlib import Path
R=Path(__file__).resolve().parent
expected={f'202611{d:02}' for d in range(1,31) if datetime.date(2026,11,d).weekday()<5 and d not in (3,23)}
oi=json.loads((R/'oi.json').read_text())
prices={}
for row in csv.DictReader((R/'prices.csv').open()):
 d=row['date']
 if d in prices: raise ValueError('Duplicate price '+d)
 o,h,l,c=[float(row[k]) for k in ('open','high','low','close')]
 if not all(math.isfinite(x) and x>0 for x in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h: raise ValueError('Invalid OHLC '+d)
 prices[d]=row
missing={'oi':sorted(expected-set(oi)),'prices':sorted(expected-set(prices))}
print(json.dumps({'expected':len(expected),'missing':missing},indent=2))
if any(missing.values()):raise SystemExit(1)
