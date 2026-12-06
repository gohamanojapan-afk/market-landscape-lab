"""Prospective opening basin exit probabilities; fixed L2, common origins."""
import json
from pathlib import Path
import numpy as np
from scipy.special import expit, softmax
from scipy.optimize import minimize
from scipy.stats import rankdata
P=Path('phase2')
src=json.loads((P/'slope-stats.json').read_text())
rows=[]
for a in src['rows']:
    b=a['open_basin']; s=a['open_scores']
    if not b or s is None:continue
    d=a['date']; p=P/d[:6]/d
    meta=json.loads(p.with_suffix('.json').read_text())
    u=np.fromfile(p.with_suffix('.bin'),dtype='<f4').reshape(-1,801)[[k.startswith('1000:') for k in meta['keys']]].sum(axis=0,dtype=float)
    x=np.arange(20000,100001,100); l,_,z,_,r=b
    side=l if a['open']-l<=r-a['open'] else r
    barrier=float((np.interp(a['open'],x,u)-np.interp(side,x,u))/max(u.max(),1))
    y=0 if a['close']<l else 2 if a['close']>r else 1
    atr=s['absolute']/s['atr'] if s['atr'] else None
    rows.append(dict(date=d,y=y,absolute=s['absolute'],slope=s['slope'],atr=s['atr'],barrier=barrier,left=(a['open']-l)/atr if atr else None,right=(r-a['open'])/atr if atr else None))
common=[a for a in rows if a['atr'] is not None]
models={'absolute':['absolute'],'atr':['atr'],'slope':['slope'],'atr_barrier':['atr','barrier']}
def fit(train,cols,multi=False):
    X=np.array([[a[k] for k in cols] for a in train]); mu=X.mean(0); sd=np.maximum(X.std(0),1e-8)
    A=np.column_stack([np.ones(len(X)),(X-mu)/sd]); y=np.array([a['y'] for a in train]); y=(y!=1).astype(int) if not multi else y
    if multi:
        def loss(w):
            B=w.reshape(A.shape[1],3); p=softmax(A@B,axis=1)
            return -np.log(np.maximum(p[np.arange(len(y)),y],1e-15)).sum()+2*np.sum(B[1:]**2)+.05*np.sum(B[0]**2)
        res=minimize(loss,np.zeros(A.shape[1]*3),method='BFGS'); B=res.x.reshape(A.shape[1],3)
        return lambda X:softmax(np.column_stack([np.ones(len(X)),(X-mu)/sd])@B,axis=1)
    def loss(w): 
        t=A@w
        return np.sum(np.logaddexp(0,t)-y*t)+2*np.sum(w[1:]**2)+.05*w[0]**2
    res=minimize(loss,np.zeros(A.shape[1]),method='BFGS'); w=res.x
    return lambda X:expit(np.column_stack([np.ones(len(X)),(X-mu)/sd])@w)
def auc(y,p):
    n=int(sum(y)); m=len(y)-n
    return float((rankdata(p)[y==1].sum()-n*(n+1)/2)/(n*m)) if n and m else None
def bins(y,p,edges):
    out=[]
    for l,r in zip(edges,edges[1:]):
        mask=(p>=l)&(p<r); n=int(mask.sum()); k=int(y[mask].sum())
        if n:
            q=k/n; den=1+1.96**2/n; mid=(q+1.96**2/(2*n))/den; rad=1.96*np.sqrt(q*(1-q)/n+1.96**2/(4*n*n))/den
            out.append(dict(lo=l,hi=r,n=n,exits=k,mean=float(p[mask].mean()),rate=q,ci=[max(0,mid-rad),min(1,mid+rad)]))
    return out
daily=[]
for i,a in enumerate(common):
    tr=common[:i]
    if i<60 or sum(t['y']!=1 for t in tr)<5:continue
    pred={k:float(fit(tr,c)(np.array([[a[j] for j in c]]))[0]) for k,c in models.items()}
    q=fit(tr,['left','right'],True)(np.array([[a['left'],a['right']]]))[0]
    pred['three_state']=float(q[0]+q[2])
    daily.append(dict(date=a['date'],y=a['y'],atr=a['atr'],alarm=a['atr']<=.564,pred=pred,three=q.tolist(),baseline=(sum(t['y']!=1 for t in tr)+.5)/(i+1)))
assert daily
y=np.array([a['y']!=1 for a in daily],int); base=np.array([a['baseline'] for a in daily]); bs=float(np.mean((base-y)**2))
summary=[]
for k in [*models,'three_state']:
    p=np.array([a['pred'][k] for a in daily]); q=np.clip(p,1e-12,1-1e-12); b=float(np.mean((p-y)**2))
    summary.append(dict(model=k,n=len(y),exits=int(y.sum()),auc=auc(y,p),brier=b,bss=1-b/bs,logloss=float(-np.mean(y*np.log(q)+(1-y)*np.log1p(-q))),calibration=bins(y,p,[0,.05,.1,.2,.4,.6,.8,1.00001])))
Y=np.array([a['y'] for a in daily]); Q=np.array([a['three'] for a in daily]); one=np.eye(3)[Y]
three=dict(n=len(Y),counts=one.sum(0).tolist(),brier=float(np.mean(np.sum((Q-one)**2,axis=1))),logloss=float(-np.mean(np.log(np.maximum(Q[np.arange(len(Y)),Y],1e-12)))),auc=[auc(one[:,j],Q[:,j]) for j in range(3)])
grid=np.linspace(0,3,121); f=fit(common,['atr']); curve=f(grid[:,None])
# Conditional coefficient uncertainty, bootstrap by contiguous blocks; descriptive only.
rng=np.random.default_rng(2026); boot=[]
for _ in range(300):
    idx=np.concatenate([np.arange(j,j+5)%len(common) for j in rng.integers(0,len(common),size=(len(common)+4)//5)])[:len(common)]
    boot.append(fit([common[j] for j in idx],['atr'])(grid[:,None]))
lo,hi=np.quantile(boot,[.025,.975],axis=0)
report=dict(sessions=src['sessions'],eligible=len(rows),common=len(common),method='Opening information only; nearest summit normalized remaining barrier; fixed L2=4, weak intercept penalty; expanding past-only common sample; 60 training days and 5 exits; ATR curve fitted on all eligible data for future use, block bootstrap pointwise intervals descriptive; Wilson bins assume independence; no live feed',summary=summary,three=three,daily=daily,baseline_brier=bs,atr_bins=bins(np.array([a['y']!=1 for a in common]),np.array([a['atr'] for a in common]),[0,.25,.5,.564,.75,1,1.5,2,1e9]),curve=[dict(x=float(x),p=float(p),lo=float(l),hi=float(h)) for x,p,l,h in zip(grid,curve,lo,hi)])
(P/'probability-stats.json').write_text(json.dumps(report,allow_nan=False))
print('PROBABILITY VALIDATION',len(rows),len(common),len(daily))
print('PROBABILITY STATS',json.dumps(summary))
