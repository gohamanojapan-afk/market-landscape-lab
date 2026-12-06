import json, csv, math
from pathlib import Path
import numpy as np
R=Path(__file__).resolve().parent
def generate(D, dates):
    xs=np.arange(45000,75001,100,dtype=float)
    months=sorted({row[0] for rows in D.values() for row in rows})
    import datetime as dt
    def expiry(m):
        d=dt.date(int(m[:4]),int(m[4:]),1)
        return m+str(8+(4-d.weekday())%7).zfill(2)
    out={}
    for s in (500,1000,2000):
        cache={}
        frames=[]
        for a,b in zip(dates,dates[1:]):
            groups={}
            for m,k,t,v in D[a]:
                if b>=expiry(m):continue
                if k not in cache:cache[k]=np.exp(-.5*((xs-k)/s)**2)
                key=m+t
                if key not in groups:groups[key]=np.zeros(len(xs))
                groups[key]+=v*cache[k]
            for key,arr in groups.items():
                rows=[(k,v) for m,k,t,v in D[a] if m+t==key]
                ref=np.array([sum(v*math.exp(-.5*((x-k)/s)**2) for k,v in rows) for x in xs])
                np.testing.assert_allclose(arr,ref,rtol=1e-12,atol=1e-9)
            frames.append({k:v.tolist() for k,v in groups.items()})
        out[str(s)]=frames
    return {'months':months,'frames':out}
def build():
    D=json.loads((R/'oi.json').read_text())
    rows=list(csv.DictReader((R/'prices.csv').open()))
    dates=sorted(D)+[rows[-1]['date']]
    assert dates[1:]==[r['date'] for r in rows]
    data=generate(D,dates)
    (R/'terrain.json').write_text(json.dumps(data,separators=(',',':')))
    t=(R/'template.html').read_text()
    for a,b in {'__DATA__':json.dumps(data,separators=(',',':')),'__DATES__':json.dumps(dates),'__PRICES__':json.dumps([[float(r[k]) for k in ('open','high','low','close')] for r in rows]),'__MAX__':str(len(rows)-1)}.items():t=t.replace(a,b)
    (R/'index.html').write_text(t)
    print('Verified all terrain components against scalar reference:',len(rows),'sessions')
if __name__=='__main__':build()
