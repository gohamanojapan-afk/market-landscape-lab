import json,csv,datetime
from pathlib import Path
R=Path(__file__).resolve().parent
D=json.loads((R/'oi.json').read_text())
P={r['date']:[float(r[k]) for k in ['open','high','low','close']] for r in csv.DictReader((R/'prices.csv').open())}
dates=sorted(D)
pairs=[(a,b) for a,b in zip(dates,dates[1:]) if b in P and datetime.datetime.strptime(b,'%Y%m%d')-datetime.datetime.strptime(a,'%Y%m%d')<=datetime.timedelta(days=4)]
if not pairs:raise SystemExit('No matching price sessions')
template=(R/'template.html').read_text()
template=template.replace('__DATA__',json.dumps({a:D[a] for a,b in pairs},separators=(',',':'))).replace('__DATES__',json.dumps([a for a,b in pairs]+[pairs[-1][1]])).replace('__PRICES__',json.dumps([P[b] for a,b in pairs])).replace('__MAX__',str(len(pairs)-1))
(R/'index.html').write_text(template)
print('Built',len(pairs),'sessions')
