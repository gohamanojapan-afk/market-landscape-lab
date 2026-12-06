from pathlib import Path
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
 b=p.chromium.launch()
 page=b.new_page()
 errors=[]
 page.on("pageerror",lambda e:errors.append(str(e)))
 page.goto(Path("index.html").resolve().as_uri())
 slider=page.locator("#day")
 assert int(slider.get_attribute("max"))==18
 for i in range(19):
  slider.evaluate("(e,i)=>{e.value=i;e.dispatchEvent(new Event('input'))}",i)
  assert page.locator("#plot circle").count()==2
  assert page.locator("#info").inner_text()
 assert not errors,errors
 b.close()
print("19 replay sessions rendered")
