"""Pre-open terrain, using actual previous session JPX OI and archived close."""
import json,tempfile
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urljoin
import exchange_calendars as xc
import pandas as pd
from collect import fetch,parse,INDEX,Links
from live_forecast import terrain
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
 links=Links();links.feed(fetch(INDEX).decode(errors='replace'))
 url=next((urljoin(INDEX,h) for h in links.links if h.endswith('Daily_Report_OSE_'+prev+'.zip')),None)
 if not url:raise ValueError('previous JPX daily report not listed: '+prev)
 with tempfile.TemporaryDirectory() as tmp:
  z=Path(tmp)/('Daily_Report_OSE_'+prev+'.zip')
  z.write_bytes(fetch(url));rows=parse(z)
 x,u=terrain(rows,day)
 assert len(u)==801 and u.max()>0
 result=dict(date=day,oi_date=prev,previous_close=round(close,2),terrain=u.tolist(),oi_source=url,price_source='archived Yahoo Finance ^N225 close',asof=now.isoformat())
 (P/'preopen.json').write_text(json.dumps(result,allow_nan=False))
 print('PREOPEN',day,prev,round(close,2),len(rows),float(u.max()))
if __name__=='__main__':main()
