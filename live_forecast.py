"""Opening-only live forecast: exact prior session OI, no current close used."""
import json, math, tempfile, hashlib
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import numpy as np
from scipy.special import ndtr
from collect import fetch,parse,INDEX,Links
from urllib.parse import urljoin
import re
from alarm_research import run,load,alarm
P=Path('phase2')
def expiry(m):
 from datetime import date
 d=date(int(m[:4]),int(m[4:]),1)
 return m+str(8+(4-d.weekday())%7).zfill(2)
def terrain_weights(rows,day):
 weights={}
 for m,k,t,v in rows:
  if day<expiry(m) and v>0:weights[int(k)]=weights.get(int(k),0)+int(v)
 return sorted([k,n] for k,n in weights.items())
def terrain(rows,day):
 x=np.arange(20000,100001,100);u=np.zeros(len(x))
 for m,k,t,v in rows:
  if day<expiry(m):u+=v*np.exp(-.5*((x-k)/1000)**2)
 return x,u
def basin(x,u,s):
 peaks=np.where((u[1:-1]<u[:-2])&(u[1:-1]<=u[2:]))[0]+1
 l=peaks[x[peaks]<s];r=peaks[x[peaks]>s]
 if not len(l) or not len(r) or s in x[peaks]:return None
 L,R=l[-1],r[0];Z=L+np.argmax(u[L:R+1]);g=abs(np.gradient(u,100))
 if Z-L<2 or R-Z<2:return None
 I=L+1+np.argmax(g[L+1:Z]);J=R-1-np.argmax(g[Z+1:R][::-1])
 if min(g[I],g[J])<=0:return None
 return [int(x[k]) for k in (L,I,Z,J,R)]
def main():
 import yfinance as yf
 import exchange_calendars as xc
 import pandas as pd
 now=datetime.now(ZoneInfo('Asia/Tokyo'));day=now.strftime('%Y%m%d')
 result=dict(date=day,asof=now.isoformat(),status='unavailable',model='SMA14 normal scale .75',target='close outside opening basin')
 try:
  old=json.loads((P/'live-forecast.json').read_text()) if (P/'live-forecast.json').exists() else {}
  if old.get('date')==day and old.get('status')=='ok' and len(old.get('terrain',[]))==801:return
  cal=xc.get_calendar('XTKS');session=pd.Timestamp(now.date())
  if not cal.is_session(session):raise ValueError('non-trading day')
  if (now.hour,now.minute)<(9,0) or (now.hour,now.minute)>=(15,30):raise ValueError('outside forecast window')
  prev=cal.previous_session(session).strftime('%Y%m%d')
  history=json.loads((P/'slope-stats.json').read_text())['rows']
  if not history or max(a['date'] for a in history if a['date']<day)!=prev:raise ValueError('historical archive not refreshed through prior session')
  df=yf.Ticker('^N225').history(start=(now.date()-timedelta(days=60)).isoformat(),end=(now.date()+timedelta(days=1)).isoformat(),auto_adjust=False)
  prices={t.strftime('%Y%m%d'):{k:float(row[k]) for k in ('Open','High','Low','Close')} for t,row in df.iterrows()}
  if day not in prices or not math.isfinite(prices[day]['Open']) or prices[day]['Open']<=0:raise ValueError('current opening price unavailable')
  days=[t.strftime('%Y%m%d') for t in cal.sessions_window(cal.previous_session(session),-15)]
  if any(d not in prices for d in days):raise ValueError('prior OHLC missing')
  tr=[]
  for a,b in zip(days,days[1:]):
   q=prices[b];c=prices[a]['Close'];tr.append(max(q['High']-q['Low'],abs(q['High']-c),abs(q['Low']-c)))
  if len(tr)!=14 or not all(math.isfinite(v) and v>0 for v in tr):raise ValueError('invalid ATR')
  atr=float(np.mean(tr))
  # Only use the actual previous trading session, not last available stale report.
  inv=json.loads(Path('archive_inventory.json').read_text()) if Path('archive_inventory.json').exists() else {}
  if prev not in inv:
   links=Links();links.feed(fetch(INDEX).decode(errors='replace'))
   for href in links.links:
    if re.search(r'Daily_Report_OSE_'+prev+r'\.zip',href,re.I):inv[prev]=urljoin(INDEX,href)
  # Cached terrain is acceptable only with matching day, prior OI date, and SHA256.
  meta=P/day[:6]/(day+'.json');binary=meta.with_suffix('.bin')
  weights=None
  if prev in inv:
   with tempfile.TemporaryDirectory() as tmp:
    z=Path(tmp)/('Daily_Report_OSE_'+prev+'.zip');z.write_bytes(fetch(inv[prev]));oi=parse(z)
   x,u=terrain(oi,day);weights=terrain_weights(oi,day);source=inv[prev]
  elif meta.exists() and binary.exists():
   m=json.loads(meta.read_text());raw=binary.read_bytes()
   if m['date']!=day or m['oi']!=prev or hashlib.sha256(raw).hexdigest()!=m['sha256']:raise ValueError('cached OI provenance mismatch')
   x=np.arange(20000,100001,100);a=np.frombuffer(raw,dtype='<f4').reshape(len(m['keys']),len(x))
   u=a[[k.startswith('1000:') for k in m['keys']]].sum(axis=0,dtype=float)
   source='validated archived prior-session OI '+m['sha256']
  else:raise ValueError('previous session OI unavailable')
  o=prices[day]['Open'];b=basin(x,u,o)
  if not b:raise ValueError('no valid opening basin')
  records=[r for r in load() if r[0]<day]
  if len(records)<60:raise ValueError('insufficient completed training observations')
  report=run(records)
  if any(not z['summary'] for z in report['targets'].values()):raise ValueError('insufficient policy validation')
  scale=.75*max(.01,float(np.sqrt(np.mean([r[2][14][3]**2 for r in records]))))
  l=(o-b[0])/atr;h=(b[-1]-o)/atr;pl=float(ndtr(-l/scale));pr=float(ndtr(-h/scale));p=pl+pr
  alarms={k:dict(**v,alarm=bool(alarm(v['rule'],p,min(l,h))),historical=report['targets'][k]['summary']['selected']) for k,v in report['deployment'].items()}
  result.update(status='ok',terrain=u.tolist(),terrain_weights=weights,open=o,atr14=atr,atr_ratio=min(l,h),left_ratio=l,right_ratio=h,basin=b,oi_date=prev,oi_source=source,price_source='Yahoo Finance ^N225',train_last=records[-1][0],train_n=len(records),scale=scale,probability=p,left=pl,right=pr,stay=1-p,alarms=alarms)
 except Exception as e:
  result['reason']=str(e)
 (P/'live-forecast.json').write_text(json.dumps(result,allow_nan=False))
 print('LIVE',json.dumps(result))
if __name__=='__main__':main()
