import json,re
from pathlib import Path
from playwright.sync_api import sync_playwright
from collect import INDEX
found={}
with sync_playwright() as p:
 b=p.chromium.launch()
 page=b.new_page()
 page.goto(INDEX,wait_until='networkidle')
 def scan():
    for href in page.locator('a[href]').evaluate_all('(els)=>els.map(e=>e.href)'):
        m=re.search(r'Daily_Report_OSE_(\d{8})\.zip',href,re.I)
        if m:found[m[1]]=href
 scan()
 options=page.locator('select').first.locator('option').evaluate_all('(els)=>els.map(e=>({value:e.value,label:e.textContent}))')
 print('Archive options:',options)
 for o in options:
    if not o['value']:continue
    try:
        page.locator('select').first.select_option(value=o['value'],timeout=5000)
        page.wait_for_timeout(1500)
        scan()
    except Exception as e:print(o,str(e))
 b.close()
found={d:u for d,u in sorted(found.items()) if '20231130'<=d<='20261204'}
Path('archive_inventory.json').write_text(json.dumps(found,indent=2))
from collections import Counter
print('Monthly counts:',dict(Counter(d[:6] for d in found)))
print('Total:',len(found))
