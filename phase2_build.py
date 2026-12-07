import json, datetime as dt, math, hashlib, io, zipfile
from pathlib import Path
import numpy as np
import yfinance as yf
from collect import fetch,parse
R=Path(__file__).resolve().parent
out=R/'phase2';out.mkdir(exist_ok=True)
raw=R/'raw';raw.mkdir(exist_ok=True)
inventory=json.loads((R/'archive_inventory.json').read_text())
df=yf.Ticker('^N225').history(start='2023-11-30',end=(dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()+dt.timedelta(days=1)).isoformat(),auto_adjust=False)
prices={t.strftime('%Y%m%d'):[float(row[k]) for k in ('Open','High','Low','Close')] for t,row in df.iterrows()}
now=dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
if (now.hour,now.minute)<(15,45):prices.pop(now.strftime('%Y%m%d'),None)
dates=sorted(prices)
xs=np.arange(20000,100001,100,dtype=float)
manifest={'scale':{},'axis':[20000,100000,100],'months':{},'missing':[]}
cache={}
def expiry(m):
 d=dt.date(int(m[:4]),int(m[4:]),1)
 return m+str(8+(4-d.weekday())%7).zfill(2)
for a,b in zip(dates,dates[1:]):
 if b<'20231201':continue
 p=prices[b]
 if not all(math.isfinite(v) and v>0 for v in p) or not p[2]<=min(p[0],p[3])<=max(p[0],p[3])<=p[1]:raise ValueError(b)
 if a not in inventory and not ((out/b[:6]/(b+'.json')).exists() and (out/b[:6]/(b+'.bin')).exists()):
  manifest['missing'].append(b);continue
 folder=out/b[:6];folder.mkdir(exist_ok=True)
 meta=folder/(b+'.json');binary=folder/(b+'.bin')
 if not(meta.exists() and binary.exists()):
  z=raw/f'Daily_Report_OSE_{a}.zip'
  if not z.exists():z.write_bytes(fetch(inventory[a]))
  try:rows=parse(z)
  except (KeyError,ValueError,zipfile.BadZipFile) as e:
   print('Rejected',a,str(e),flush=True);manifest['missing'].append(b);continue
  groups={}
  for m,k,t,v in rows:
   if b>=expiry(m):continue
   for s in (500,1000,2000):
    key=(s,k)
    if key not in cache:cache[key]=np.exp(-.5*((xs-k)/s)**2)
    g=groups.setdefault(f'{s}:{m}:{t}',np.zeros(len(xs)))
    g+=v*cache[key]
  keys=sorted(groups)
  arr=np.array([groups[k] for k in keys],dtype='<f4')
  for i,k in enumerate(keys):np.testing.assert_allclose(arr[i],groups[k],rtol=1e-6,atol=1e-7)
  binary.write_bytes(arr.tobytes())
  meta.write_text(json.dumps({'date':b,'oi':a,'prices':p,'keys':keys,'sha256':hashlib.sha256(binary.read_bytes()).hexdigest()}))
 record=json.loads(meta.read_text())
 if record['oi']!=a:raise ValueError('Unexpected OI date '+b)
 if record['prices']!=p:
  record['prices']=p;meta.write_text(json.dumps(record))
 arr=np.fromfile(binary,dtype='<f4').reshape(len(record['keys']),len(xs))
 for s in (500,1000,2000):
  for m in ['all']+sorted({k.split(':')[1] for k in record['keys']}):
   for c in (-1,0,1):
    for p in (-1,0,1):
     v=np.zeros(len(xs))
     for key,row in zip(record['keys'],arr):
      ss,mm,t=key.split(':')
      if ss==str(s) and (m=='all' or m==mm):v+=(c if t=='C' else p)*row
     key=f'{s}:{m}:{c}:{p}'
     manifest['scale'][key]=max(manifest['scale'].get(key,1),float(np.max(np.abs(v))))
 manifest['months'].setdefault(b[:6],[]).append(b)
 print(b,'ready',flush=True)
manifest['completed_through']=max((d for ds in manifest['months'].values() for d in ds),default='')
(out/'manifest.json').write_text(json.dumps(manifest))
print('Sessions:',sum(map(len,manifest['months'].values())),'Missing:',len(manifest['missing']))
