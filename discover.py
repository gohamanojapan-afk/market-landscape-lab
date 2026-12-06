import re,json,sys
from pathlib import Path
from playwright.sync_api import sync_playwright
from collect import INDEX,fetch
import zipfile,io
month=sys.argv[1] if len(sys.argv)>1 else '202611'
out=Path('raw');out.mkdir(exist_ok=True)
found={}
with sync_playwright() as p:
 browser=p.chromium.launch(headless=True)
 page=browser.new_page()
 page.goto(INDEX,wait_until='networkidle')
 def scan():
  for href in page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)'):
   m=re.search(r'Daily_Report_OSE_('+month+r'\d{2})\.zip',href,re.I)
   if m:found[m[1]]=href
 scan()
 for i in range(page.locator('select').count()):
  selector=page.locator('select').nth(i)
  options=selector.locator('option').evaluate_all("(els)=>els.map(e=>({value:e.value,label:e.textContent}))")
  print("Archive options:",options)
  for option in options:
   if not option['value']:continue
   try:
    page.locator('select').nth(i).select_option(value=option['value'],timeout=5000)
    page.wait_for_timeout(1500)
    scan()
   except Exception as e:print("Archive selection:",str(e))
   if month+'30' in found and month=='202610':break
 browser.close()
print(json.dumps(found,indent=2))
if not found:raise SystemExit('Archive discovery found no ZIP links')
for date,url in sorted(found.items()):
 raw=fetch(url)
 with zipfile.ZipFile(io.BytesIO(raw)) as z:
  if z.testzip():raise ValueError(date+' corrupt ZIP')
 (out/f'Daily_Report_OSE_{date}.zip').write_bytes(raw)
