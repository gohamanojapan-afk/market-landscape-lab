"""Pre-open terrain, using actual previous session JPX OI and archived close."""
import json,tempfile,hashlib
import numpy as np
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urljoin
import exchange_calendars as xc
import pandas as pd
from collect import fetch,parse,INDEX,Links
from live_forecast import terrain,terrain_weights
P=Path('phase2')
def main():
 now=datetime.now(ZoneInfo('Asia/Tokyo'))
 cal=xc.get_calendar('XTKS')
 session=pd.Timestamp(now.date())
 if not cal.is_session(session):return
 day=now.strftime('%Y%m%d')
 prev=cal.previous_session(session).strftime('%Y%m%d')
 meta=json.loads((P/prev[:6]/(prev+'.json')).read_text())
 manifest=json.loads((P/'manifest.json').read_text())
 assert meta['date']==prev and manifest['completed_through']>=prev
 close=meta['prices'][3]
 assert 20000<=close<=100000
 url=None
 weights=None
 try:
  archive=Path('archive')/(prev[:6]+'.json')
  rows=json.loads(archive.read_text()).get(prev) if archive.exists() else None
  if rows:
   url='JPX daily report archive '+prev
  else:
   links=Links();links.feed(fetch(INDEX).decode(errors='replace'))
   url=next((urljoin(INDEX,h) for h in links.links if h.endswith('Daily_Report_OSE_'+prev+'.zip')),None)
   if not url:raise ValueError('previous JPX daily report not listed: '+prev)
   with tempfile.TemporaryDirectory() as tmp:
    z=Path(tmp)/('Daily_Report_OSE_'+prev+'.zip')
    z.write_bytes(fetch(url));rows=parse(z)
  x,u=terrain(rows,day);weights=terrain_weights(rows,day);oi_date=prev;status='fresh'
 except Exception as e:
  # Explicit provisional view, never claim old OI is current.
  print('Full prior-day report unavailable:',e)
  raw=(P/prev[:6]/(prev+'.bin')).read_bytes()
  assert hashlib.sha256(raw).hexdigest()==meta['sha256']
  a=np.frombuffer(raw,dtype='<f4').reshape(len(meta['keys']),801)
  u=a[[k.startswith('1000:') for k in meta['keys']]].sum(axis=0,dtype=float)
  oi_date=meta['oi'];status='stale';url='archived '+meta['sha256']
 assert len(u)==801 and u.max()>0
 result=dict(date=day,oi_date=oi_date,previous_session=prev,status=status,previous_close=round(close,2),terrain=u.tolist(),terrain_weights=weights,oi_source=url,price_source='archived Yahoo Finance ^N225 close',asof=now.isoformat())
 (P/'preopen.json').write_text(json.dumps(result,allow_nan=False))
 print('PREOPEN',day,prev,round(close,2),status,oi_date,float(u.max()))
if __name__=='__main__':main()
