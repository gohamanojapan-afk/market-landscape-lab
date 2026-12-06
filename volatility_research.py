"""Walk-forward variance forecasts, common samples and fixed ridge penalty."""
import json
from pathlib import Path
import numpy as np
P=Path('phase2')
m=json.loads((P/'manifest.json').read_text())
dates=sorted(d for ds in m['months'].values() for d in ds)
x=np.arange(20000,100001,100)
rows=[]
for i,d in enumerate(dates):
    p=P/d[:6]/d
    a=json.loads(p.with_suffix('.json').read_text())
    arr=np.fromfile(p.with_suffix('.bin'),dtype='<f4').reshape(-1,len(x))
    groups={}
    for k,v in zip(a['keys'],arr):
        s,mo,t=k.split(':')
        if s=='1000': groups[mo]=groups.get(mo,0)+v.astype(float)
    raw=sum(groups.values()); u=raw/max(raw.max(),1)
    o,h,l,c=a['prices']
    prev=rows[-1] if i and not any(dates[i-1]<z<d for z in m['missing']) else None
    ret=np.log(c/prev['c']) if prev else None
    tr=max(h-l,abs(h-prev['c']),abs(l-prev['c']))/prev['c'] if prev else None
    peaks=np.where((u[1:-1]<u[:-2])&(u[1:-1]<=u[2:]))[0]+1
    left=peaks[x[peaks]<c]; right=peaks[x[peaks]>c]
    f=None
    if len(left) and len(right) and prev:
        L,R=left[-1],right[0]; Z=L+np.argmax(u[L:R+1])
        if L<Z<R:
            f=[float(2*u[Z]-u[Z-1]-u[Z+1]),float(min(u[Z]-u[L],u[Z]-u[R])),float((x[R]-x[L])/c),float(min(c-x[L],x[R]-c)/c),float(np.mean(abs(u-prev['u']))),float(groups[min(groups)].sum()/max(raw.sum(),1))]
    rows.append(dict(c=c,ret=ret,tr=tr,u=u,f=f))
features=['curvature','barrier','width','boundary_distance','terrain_change','front_share']
X={}
for i in range(19,len(rows)):
    a=rows[i]; hist=rows[i-19:i+1]
    if a['f'] is None or any(z['ret'] is None for z in hist): continue
    rr=np.array([z['ret'] for z in hist])
    base=[np.log(max(np.mean(rr[-k:]**2),1e-10)) for k in (1,5,20)]
    base.append(np.log(max(np.mean([z['tr'] for z in hist]),1e-8)))
    X[i]=np.array(base+a['f'])
out=[]; daily=[]
for h in (1,5):
    Y={i:float(np.mean([rows[j]['ret']**2 for j in range(i+1,i+h+1)])) for i in X if i+h<len(rows) and all(rows[j]['ret'] is not None for j in range(i+1,i+h+1))}
    for i in X:
        train=[j for j in Y if j+h<=i and j%h==0]
        if len(train)<20: continue
        assert max(train)+h<=i
        pred={'HV20':float(np.exp(X[i][2]))}
        for name,cols in [('price',list(range(4))),('terrain',list(range(10)))]+[(f,list(range(4))+[4+k]) for k,f in enumerate(features)]:
            a=np.array([X[j][cols] for j in train]); mu=a.mean(0); sd=np.maximum(a.std(0),1e-8)
            a=np.column_stack([np.ones(len(a)),np.clip((a-mu)/sd,-5,5)])
            q=np.r_[1,np.clip((X[i][cols]-mu)/sd,-5,5)]
            y=np.log(np.maximum([Y[j] for j in train],1e-10))
            b=np.linalg.solve(a.T@a+np.diag([0]+[20]*len(cols)),a.T@y)
            # Training-only retransformation correction; exploratory.
            pred[name]=float(np.clip(np.exp(q@b)*np.mean(np.exp(y-a@b)),1e-10,1))
        daily.append(dict(date=dates[i],horizon=h,pred=pred,actual=Y.get(i)))
        if i in Y and i%h==0: out.append(daily[-1])
summary=[]
for h in (1,5):
    z=[a for a in out if a['horizon']==h]
    assert z
    y=np.array([a['actual'] for a in z])
    for name in z[0]['pred']:
        p=np.array([a['pred'][name] for a in z])
        summary.append(dict(horizon=h,model=name,n=len(z),qlike=float(np.mean(np.log(p)+y/p)),rv_mae=float(np.mean(abs(np.sqrt(p)-np.sqrt(y))))))
report=dict(method='Close-to-close mean squared log returns; fixed ridge 20; train-only scaling and retransformation; common samples; nonoverlap evaluation; exploratory feature comparisons; no signed GEX or intraday data',sessions=len(rows),summary=summary,daily=daily)
(P/'volatility-stats.json').write_text(json.dumps(report,allow_nan=False))
print('VOLATILITY VALIDATION',len(rows),len(out))
print('VOLATILITY STATS',json.dumps(summary))
