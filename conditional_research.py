"""Conditional Gaussian transition: ridge interactions, purged chronological evaluation."""
import json, calendar, datetime as dt
from pathlib import Path
import numpy as np
from scipy.special import ndtr
P=Path('phase2')
m=json.loads((P/'manifest.json').read_text())
dates=sorted(d for ds in m['months'].values() for d in ds)
x=np.arange(20000,100001,100)
def contiguous(i,j):
    return not any(dates[i]<d<dates[j] for d in m['missing'])
def expiry(k):
    y,mo=int(k[:4]),int(k[4:])
    return dt.date(y,mo,1)+dt.timedelta(days=(4-dt.date(y,mo,1).weekday())%7+7)
def norm(v): return v/max(v.max(),1)
rows=[]
for i,d in enumerate(dates):
    p=P/d[:6]/d
    a=json.loads(p.with_suffix('.json').read_text())
    arr=np.fromfile(p.with_suffix('.bin'),dtype='<f4').reshape(-1,len(x))
    groups={}
    for k,v in zip(a['keys'],arr):
        s,mo,t=k.split(':')
        if s=='1000': groups[mo]=groups.get(mo,0)+v.astype(float)
    months=sorted(groups)
    c=a['prices'][3]; u=norm(sum(groups.values())); near=norm(groups[months[0]])
    now=dt.datetime.strptime(d,'%Y%m%d').date()
    days=max(0,(expiry(months[0])-now).days)
    ds=[rows[j]['c']-rows[j-1]['c'] for j in range(max(1,i-19),i) if contiguous(j-1,j)]
    if i and contiguous(i-1,i): ds.append(c-rows[-1]['c'])
    s=max(100,float(np.sqrt(np.mean(np.square(ds))))) if len(ds)>=5 else 600.
    g=np.gradient(u,100)*1000; gn=np.gradient(near,100)*1000
    slope=np.interp(c,x,g); ns=np.interp(c,x,gn)
    peaks=np.where((u[1:-1]>=u[:-2])&(u[1:-1]>u[2:]))[0]+1
    z=min(peaks,key=lambda j:abs(x[j]-c)) if len(peaks) else int(np.argmax(u))
    curvature=-np.gradient(g,100)[z]*1000
    change=np.interp(c,x,g-rows[-1]['g']) if i and contiguous(i-1,i) else 0.
    # Dimensionless, bounded interactions, fixed before evaluation.
    f=np.array([slope,ns,slope*np.exp(-days/7),slope*np.clip(np.log(s/1000),-2,2),slope*np.clip(curvature,0,2),change])
    rows.append(dict(c=c,s=s,g=g,f=f,days=days,month=months[0],curvature=float(curvature),change=float(change)))
def scores(mu,s,y):
    z=(y-mu)/s
    return [float(np.log(s*np.sqrt(2*np.pi))+z*z/2),float(s*(z*(2*ndtr(z)-1)+2*np.exp(-z*z/2)/np.sqrt(2*np.pi)-1/np.sqrt(np.pi))),float(abs(z)<=1.644853626951)]
results=[]; latest={}
for h in range(1,6):
    # Nonoverlapping training and test windows per horizon, fixed phase.
    eligible=[i for i in range(0,len(rows)-h,h) if contiguous(i,i+h)]
    for i in sorted(set([j for j in eligible if j>=60]+[len(rows)-1])):
        train=[j for j in eligible if j+h<=i]
        assert all(j+h<=i for j in train)
        # Fixed strong ridge penalty; no hyperparameter selection on test data.
        F=np.array([rows[j]['f'] for j in train])
        Y=np.array([(rows[j+h]['c']-rows[j]['c'])/(rows[j]['s']*np.sqrt(h)) for j in train])
        beta=np.linalg.solve(F.T@F+20*np.eye(6),F.T@Y)
        r=rows[i]; s=r['s']*np.sqrt(h); mu=r['c']+s*float(r['f']@beta)
        assert np.isfinite(mu)
        if i==len(rows)-1:
            latest[str(h)]=dict(baseline=r['c'],conditional=mu,sd=s,beta=beta.tolist(),train=len(train))
        else:
            y=rows[i+h]['c']
            results.append(dict(date=dates[i],horizon=h,baseline=scores(r['c'],s,y),conditional=scores(mu,s,y),train=len(train)))
summary=[]
for h in range(1,6):
    z=[r for r in results if r['horizon']==h]
    assert z
    for k in ('baseline','conditional'):
        v=np.mean([r[k] for r in z],axis=0)
        summary.append(dict(horizon=h,model=k,n=len(z),nll=float(v[0]),crps=float(v[1]),coverage90=float(v[2])))
report=dict(sessions=len(rows),method='Fixed ridge 20; six bounded terrain interactions; nonoverlapping horizon-specific windows; only matured outcomes; Gaussian mean adjustment, same volatility; second Friday SQ proxy not holiday adjusted; no independent significance claims',features=['all slope','near slope','SQ interaction','volatility interaction','valley curvature interaction','slope change'],date=dates[-1],latest=latest,summary=summary,results=results)
(P/'conditional-stats.json').write_text(json.dumps(report,allow_nan=False))
print('CONDITIONAL VALIDATION',len(rows),len(results))
print('CONDITIONAL STATS',json.dumps(summary))
