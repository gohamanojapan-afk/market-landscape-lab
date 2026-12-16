import json, datetime as dt, math, hashlib, io, zipfile
from pathlib import Path
import numpy as np
import yfinance as yf
import exchange_calendars as xc
import pandas as pd
def valid_prices(p):
 return isinstance(p,list) and len(p)==4 and all(isinstance(v,(int,float)) and math.isfinite(v) and v>0 for v in p) and p[2]<=min(p[0],p[3])<=max(p[0],p[3])<=p[1]
def session_pairs(now):
 cal=xc.get_calendar('XTKS')
 last=now.date() if (now.hour,now.minute)>=(15,45) else now.date()-dt.timedelta(days=1)
 days=[d.strftime('%Y%m%d') for d in cal.sessions_in_range(pd.Timestamp('2023-11-30'),pd.Timestamp(last))]
 return list(zip(days,days[1:]))
def read_meta(path):
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return {}
def matches(record,b,a,binary):
 return record.get('date')==b and record.get('oi')==a and binary.is_file() and hashlib.sha256(binary.read_bytes()).hexdigest()==record.get('sha256')
def archived_rows(root,day):
 p=root/'archive'/(day[:6]+'.json')
 return read_meta(p).get(day)
if __name__=='__main__' and __import__('sys').argv[1:]==['--self-test']:
 from tempfile import TemporaryDirectory
 pairs=dict((b,a) for a,b in session_pairs(dt.datetime(2026,12,16,17,0)))
 assert pairs['20261216']=='20261215' and pairs['20261214']=='20261211'
 with TemporaryDirectory() as d:
  f=Path(d)/'terrain.bin';f.write_bytes(b'test')
  r={'date':'20261216','oi':'20261214','sha256':hashlib.sha256(b'test').hexdigest()}
  assert not matches(r,'20261216','20261215',f)
  r['oi']='20261215';assert matches(r,'20261216','20261215',f)
  f.write_bytes(b'corrupt');assert not matches(r,'20261216','20261215',f)
 assert valid_prices([10,12,9,11]) and not valid_prices([10,9,12,11])
 print('Trading-calendar and cached OI provenance self-test passed')
 raise SystemExit(0)

from collect import fetch,parse
R=Path(__file__).resolve().parent
out=R/'phase2';out.mkdir(exist_ok=True)
raw=R/'raw';raw.mkdir(exist_ok=True)
inventory=json.loads((R/'archive_inventory.json').read_text())
df=yf.Ticker('^N225').history(start='2023-11-30',end=(dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()+dt.timedelta(days=1)).isoformat(),auto_adjust=False)
prices={t.strftime('%Y%m%d'):[float(row[k]) for k in ('Open','High','Low','Close')] for t,row in df.iterrows()}
now=dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
if (now.hour,now.minute)<(15,45):prices.pop(now.strftime('%Y%m%d'),None)
pairs=session_pairs(now)
xs=np.arange(20000,100001,100,dtype=float)
manifest={'scale':{},'axis':[20000,100000,100],'months':{},'missing':[]}
cache={}
def expiry(m):
 d=dt.date(int(m[:4]),int(m[4:]),1)
 return m+str(8+(4-d.weekday())%7).zfill(2)
for a,b in pairs:
 if b<'20231201':continue
 folder=out/b[:6];folder.mkdir(exist_ok=True)
 meta=folder/(b+'.json');binary=folder/(b+'.bin')
 record=read_meta(meta)
 p=prices.get(b)
 if not valid_prices(p):
  # A transport/provider gap must not erase an already archived session.
  if record.get('date')==b and valid_prices(record.get('prices')):
   p=record['prices'];print('Using archived OHLC',b,flush=True)
  else:
   print('Missing OHLC',b,flush=True);manifest['missing'].append(b);continue
 if not matches(record,b,a,binary):
  rows=archived_rows(R,a)
  if rows is None:
   if a not in inventory:
    print('Missing prior-session OI',b,a,flush=True);manifest['missing'].append(b);continue
   z=raw/f'Daily_Report_OSE_{a}.zip'
   if not z.exists():z.write_bytes(fetch(inventory[a]))
   try:rows=parse(z)
   except (KeyError,ValueError,zipfile.BadZipFile) as e:
    print('Rejected',a,str(e),flush=True);manifest['missing'].append(b);continue
  if not rows:
   print('Empty OI',a,flush=True);manifest['missing'].append(b);continue
  if record and record.get('oi')!=a:print('Repairing incorrect prior-session OI',b,record.get('oi'),'->',a,flush=True)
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
 if not matches(record,b,a,binary):raise ValueError('Unexpected OI date or hash '+b)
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
