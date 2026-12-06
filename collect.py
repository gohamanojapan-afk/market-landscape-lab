import argparse, datetime as dt, io, json, re, subprocess, urllib.request, urllib.parse, zipfile
from pathlib import Path
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parent
INDEX='https://www.jpx.co.jp/markets/statistics-derivatives/daily/index.html'
class Links(HTMLParser):
 def __init__(self): super().__init__(); self.links=[]
 def handle_starttag(self,tag,attrs):
  if tag=='a': self.links.extend(v for k,v in attrs if k=='href' and v)
def fetch(url):
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'MarketLandscapeLab/0.1 (personal research)'}),timeout=30) as r:return r.read()
def parse(path):
 date=re.search(r'(\d{8})',path.name)[1]
 with zipfile.ZipFile(path) as z: pdf=z.read(f'siop_dyr_{date}.pdf')
 txt=subprocess.run(['pdftotext','-layout','-','-'],input=pdf,stdout=subprocess.PIPE,check=True).stdout.decode()
 rows={}; side=None
 for line in txt.splitlines():
  if line.strip()=='Nikkei 225 mini Options':break
  if 'Put Options' in line:side='P'
  if 'Call Options' in line:side='C'
  m=re.match(r'^\s*(\d{6})\s+\d{2}\.\d{2}\s+([\d,]+)\s+(\d{9})\s+.*?\s+([\d,]+|…)\s*$',line)
  if m and side:
   month,k,code,n=m.groups(); n=0 if n=='…' else int(n.replace(',','')); key=(month,int(k.replace(',','')),side)
   if key in rows:raise ValueError(f'duplicate {date} {key}')
   rows[key]=n
 if not rows or {k[2] for k in rows}!={'C','P'}:raise ValueError(f'empty/incomplete {date}')
 return [[*k,v] for k,v in rows.items() if v]
def main():
 p=argparse.ArgumentParser();p.add_argument('--month',default='202611');p.add_argument('--input',type=Path,default=ROOT/'raw');p.add_argument('--download',action='store_true');p.add_argument('--index',action='append',default=[]);a=p.parse_args();a.input.mkdir(parents=True,exist_ok=True)
 if a.download:
  for url in a.index or [INDEX]:
   links=Links();links.feed(fetch(url).decode('utf-8',errors='replace'))
   for href in links.links:
    m=re.search(r'Daily_Report_OSE_('+a.month+r'\d{2})\.zip',href,re.I)
    if m:
     dest=a.input/f'Daily_Report_OSE_{m[1]}.zip'
     if not dest.exists():
      raw=fetch(urllib.parse.urljoin(url,href))
      with zipfile.ZipFile(io.BytesIO(raw)) as z:
       if z.testzip():raise ValueError('Corrupt ZIP')
      dest.write_bytes(raw)
 data={}
 for path in sorted(a.input.glob(f'Daily_Report_OSE_{a.month}*.zip')):
  date=re.search(r'\d{8}',path.name)[0];data[date]=parse(path);print(date,len(data[date]),sum(r[3] for r in data[date]))
 if not data:raise SystemExit('No matching reports; supply archive index URL or local ZIPs')
 (ROOT/'oi.json').write_text(json.dumps(data,separators=(',',':')))
 print('Report dates:',len(data))
if __name__=='__main__':main()
