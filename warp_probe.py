import re,json,io,zipfile
from urllib.parse import urljoin
from pathlib import Path
from playwright.sync_api import sync_playwright
from collect import fetch,parse,INDEX
results=[]
with sync_playwright() as p:
 b=p.chromium.launch()
 page=b.new_page()
 for stamp in ['20240615000000','20250614000000','20260620000000']:
  url='https://warp.ndl.go.jp/web/'+stamp+'/'+INDEX
  record={'requested':url}
  try:
   response=page.goto(url,wait_until='domcontentloaded',timeout=60000)
   page.wait_for_timeout(2000)
   links=page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
   for frame in page.frames:
    if frame!=page.main_frame:
     links+=frame.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)')
   record.update(status=response.status,url=page.url,links=[u for u in links if re.search(r'Daily_Report_OSE_\d{8}\.zip',u,re.I)])
   for u in record['links'][:1]:
    d=re.search(r'Daily_Report_OSE_(\d{8})',u,re.I)[1]
    try:
     data=fetch(u)
     z=Path('Daily_Report_OSE_'+d+'.zip');z.write_bytes(data)
     with zipfile.ZipFile(io.BytesIO(data)) as f:record['zip_members']=f.namelist()
     record['parsed_rows']=len(parse(z))
    except Exception as e:record['sample_error']=str(e)
  except Exception as e:record['error']=str(e)
  results.append(record)
  print(json.dumps(record,ensure_ascii=False),flush=True)
 b.close()
Path('warp_probe.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
