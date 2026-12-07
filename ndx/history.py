"""NDX history adapter. Run locally on licensed files; never upload source data.
Input: one daily snapshot CSV per actual OI date (YYYY-MM-DD.csv), and
NDX daily OHLC CSV (date,open,high,low,close). OI dates mean close-of-session,
not vendor quote_date if the vendor reports prior-close OI.
"""
import argparse, csv, json, math, re, sys
from datetime import date
from pathlib import Path
from collections import defaultdict
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
ROOTS={'NDX','NDXP'}
def day(s):
    s=str(s).strip()
    if re.fullmatch(r'\d{8}',s): s=s[:4]+'-'+s[4:6]+'-'+s[6:]
    if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}',s):
        m,d,y=map(int,s.split('/'));return date(y,m,d).isoformat()
    return date.fromisoformat(s).isoformat()
def key(s): return re.sub(r'[^a-z0-9]','',s.lower())
def normalize(path):
    rows=[];seen=set()
    with open(path,encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        headers={key(h):h for h in (reader.fieldnames or [])}
        def get(row,*names):
            for name in names:
                if key(name) in headers:
                    v=row.get(headers[key(name)])
                    if v is not None and v.strip():return v.strip()
            return ''
        for row in reader:
            contract=get(row,'contract','option symbol','option ticker','contract symbol','symbol')
            # Only parse standardized OCC/OSI contract identifier; do not infer root from underlying.
            m=re.fullmatch(r'(NDXP|NDX)\s*(\d{6})([CP])(\d{8})',contract.upper().removeprefix('O:'))
            root=get(row,'root','option root','option symbol','options symbol','symbol','option class').upper()
            if m:
                root=m[1];exp=day('20'+m[2]);typ=m[3];strike=int(m[4])/1000
            elif root in ROOTS:
                exp=day(get(row,'expiry','expiration','expiration date','contract date','maturity date'))
                typ=get(row,'type','put call','call put','option type','put/call').upper()
                typ={'CALL':'C','PUT':'P'}.get(typ,typ)
                strike=float(get(row,'strike','strike price','exercise price').replace(',',''))
            else:
                continue
            oi=float(get(row,'open_interest','open interest','open int','oi').replace(',',''))
            if not (math.isfinite(strike) and strike>0 and typ in ('C','P') and math.isfinite(oi) and oi>=0 and oi.is_integer()):
                raise ValueError('invalid contract row')
            k=(root,exp,strike,typ)
            if k in seen:raise ValueError('duplicate contract '+str(k))
            seen.add(k);rows.append((*k,int(oi)))
    if not rows or not any(r[4]>0 for r in rows):raise ValueError('no positive NDX/NDXP OI; check source schema and root coverage')
    return rows
def write_csv(path,rows):
    with open(path,'w',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['root','expiry','strike','type','open_interest']);w.writerows(rows)
def terrain(rows,d,sigma,price):
    import numpy as np
    sums=defaultdict(int)
    for root,e,k,t,oi in rows:
        if e>d or (e==d and root=='NDXP'):sums[k]+=oi
    if not sums or not sum(sums.values()):return None,None
    lo=max(0,math.floor((min(price,*sums)-4*sigma)/25)*25)
    hi=math.ceil((max(price,*sums)+4*sigma)/25)*25
    if (hi-lo)/25>10000:raise ValueError('strike range too large')
    x=np.arange(lo,hi+25,25);u=np.zeros(len(x))
    for k,oi in sums.items():u+=oi*np.exp(-.5*((x-k)/sigma)**2)
    return x,u
def basin(x,u,p):
    import numpy as np
    if x is None:return None
    peaks=np.where((u[1:-1]<u[:-2])&(u[1:-1]<=u[2:]))[0]+1
    l=peaks[x[peaks]<p];r=peaks[x[peaks]>p]
    if not len(l) or not len(r) or p in x[peaks]:return None
    L,R=l[-1],r[0];Z=L+np.argmax(u[L:R+1]);g=abs(np.gradient(u,25))
    if Z-L<2 or R-Z<2:return None
    I=L+1+np.argmax(g[L+1:Z]);J=R-1-np.argmax(g[Z+1:R][::-1])
    if min(g[I],g[J])<=0:return None
    return [int(x[k]) for k in (L,I,Z,J,R)]
def prices(path):
    out={}
    with open(path,encoding='utf-8-sig',newline='') as f:
        for raw in csv.DictReader(f):
            r={key(k):v for k,v in raw.items()}
            d=day(r['date']);o,h,l,c=map(lambda k:float(r[k]),('open','high','low','close'))
            if d in out or not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h:raise ValueError('invalid NDX OHLC '+d)
            out[d]=(o,h,l,c)
    return out
def build(directory,ohlc,sigma=450):
    import numpy as np
    import exchange_calendars as xc
    cal=xc.get_calendar('XNYS')
    bars=prices(ohlc)
    sessions=[s.strftime('%Y-%m-%d') for s in cal.sessions_in_range(min(bars),max(bars))]
    records=[];details=[];tr=[];last=None;missing=[]
    for i,d in enumerate(sessions):
        if d not in bars:
            last=None;tr=[];missing.append(d);continue
        o,h,l,c=bars[d]
        if i and last is not None:
            prev=sessions[i-1];path=directory/(prev+'.csv')
            if path.exists() and len(tr)>=20:
                rows=normalize(path);x,u=terrain(rows,d,sigma,o);b=basin(x,u,o)
                if b:
                    z={}
                    for n in (10,14,20):
                        atr=float(np.mean(tr[-n:]));a=(o-b[0])/atr;v=(b[-1]-o)/atr
                        z[n]=[min(a,v),a,v,(c-o)/atr]
                    y=int(c<b[0] or c>b[-1]);records.append((d,y,z))
                    details.append(dict(date=d,oi_date=prev,open=o,close=c,basin=b,y=y,atr14=float(np.mean(tr[-14:]))))
            elif not path.exists():missing.append(prev)
        if last is not None:
            v=max(h-l,abs(h-last),abs(l-last))
            if v>0:tr.append(v)
            else:tr=[]
        last=c
    result=dict(sigma=sigma,n=len(records),exits=sum(a[1] for a in records),missing=sorted(set(missing)),rows=details,status='insufficient_history')
    if len(records)>=80 and result['exits']>=5 and sum(a[1] for a in records[:60])>=3:
        from alarm_research import run
        # Only classify as evaluated when the chronological outer test has both classes.
        report=run(records)
        def evaluable(v):
            y=[r['y'] for r in v['daily']]
            return bool(v['summary']) and 0<sum(y)<len(y)
        if all(evaluable(v) for v in report['targets'].values()):
            result.update(status='evaluated_research',alarms=report)
        else:
            result['reason']='outer chronological test lacks both exits and non-exits'
    return result
def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'a.csv'
        p.write_text('contract,expiration,type,strike,open_interest\nNDX   261218C27000000,2026-12-18,C,27000,100\nNDXP  261207P26500000,2026-12-07,P,26500,50\nQQQ   261218C00500000,2026-12-18,C,500,999\n')
        a=normalize(p);assert len(a)==2 and a[0]==('NDX','2026-12-18',27000,'C',100)
        write_csv(p,a);assert normalize(p)==a
        x,u=terrain(a,'2026-12-07',450,27000)
        assert u.max()>100
        x,u=terrain(a,'2026-12-08',450,27000)
        assert abs(u.max()-100)<1e-8
        p.write_text('root,expiry,strike,type,open_interest\nNDX,2026-12-18,27000,C,2\nNDX,2026-12-18,27000,C,3\n')
        try:normalize(p)
        except ValueError:pass
        else:raise AssertionError('duplicate accepted')
    print('NDX adapter tests passed (synthetic fixtures only)')
def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='cmd',required=True)
    n=s.add_parser('normalize');n.add_argument('input',type=Path);n.add_argument('output',type=Path)
    h=s.add_parser('history');h.add_argument('directory',type=Path);h.add_argument('ohlc',type=Path);h.add_argument('output',type=Path);h.add_argument('--sigma',type=float,default=450,choices=[225,450,900])
    s.add_parser('selftest');a=p.parse_args()
    if a.cmd=='normalize':write_csv(a.output,normalize(a.input))
    elif a.cmd=='history':
        report=build(a.directory,a.ohlc,a.sigma);a.output.write_text(json.dumps(report,allow_nan=False));print(report['status'],report['n'],report['exits'])
    else:selftest()
if __name__=='__main__':main()
