"""Chronological density forecast experiment; frozen origin terrain."""
import json
from pathlib import Path
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.special import ndtr
P=Path('phase2')
m=json.loads((P/'manifest.json').read_text())
dates=sorted(d for ds in m['months'].values() for d in ds)
x=np.arange(20000,100001,100,dtype=float)
rows=[]
for d in dates:
    p=P/d[:6]/d
    a=json.loads(p.with_suffix('.json').read_text())
    v=np.fromfile(p.with_suffix('.bin'),dtype='<f4').reshape(-1,len(x))
    u=v[[k.startswith('1000:') for k in a['keys']]].sum(axis=0,dtype=float)
    rows.append((a['prices'][3],u))
def adjacent(i,j):
    return not any(dates[i]<d<dates[j] for d in m['missing'])
def norm(p):
    p=np.maximum(p,0)
    return p/p.sum()
def gaussian(c,s):
    return norm(np.exp(-.5*((x-c)/s)**2))
def forecasts(c,u,s):
    # Fixed parameter candidates; D is semi-Lagrangian drift/diffusion splitting.
    v=u/max(u.max(),1)
    out={}
    out['A']={0:[gaussian(c,s*np.sqrt(h)) for h in range(1,6)]}
    out['B']={0:[norm(u)]*5}
    out['C']={t:[norm(np.exp((v-v.max())/t))]*5 for t in (.05,.1,.2,.5,1)}
    out['D']={}
    for k in (0,250,1000,4000):
        p=gaussian(c,35)
        seq=[]
        drift=k*np.gradient(v,x)*1000/4
        dest=np.clip((x+drift-x[0])/100,0,len(x)-1)
        lo=dest.astype(int); hi=np.minimum(lo+1,len(x)-1); w=dest-lo
        for h in range(5):
            for _ in range(4):
                q=np.bincount(lo,p*(1-w),minlength=len(x))+np.bincount(hi,p*w,minlength=len(x))
                p=norm(gaussian_filter1d(q,s/200,mode='reflect'))
            seq.append(p.copy())
        out['D'][k]=seq
    return out
def score(p,y):
    cdf=np.cumsum(p)
    density=np.interp(y,x,p,left=0,right=0)/100
    q=np.interp([.05,.95],cdf,x)
    return [-np.log(max(density,1e-15)),float(100*np.sum((cdf-(x>=y))**2)),float(q[0]<=y<=q[1])]
pending=[]; past=[]; results=[]; latest=None
for i,(c,u) in enumerate(rows):
    # Only outcomes known by this origin enter parameter selection.
    for end,h,model,k,sc in pending:
        if end==i: past.append((h,model,k,sc))
    ds=[rows[j][0]-rows[j-1][0] for j in range(max(1,i-19),i+1) if adjacent(j-1,j)]
    s=max(100,np.sqrt(np.mean(np.square(ds)))) if len(ds)>=5 else 600
    fc=forecasts(c,u,s)
    selected={}
    for h in range(1,6):
        for model,candidates in fc.items():
            def loss(k):
                z=[sc[0] for hh,mm,kk,sc in past if hh==h and mm==model and kk==k]
                return np.mean(z) if z else 0
            k=min(candidates,key=loss)
            p=candidates[k][h-1]
            assert np.isfinite(p).all() and abs(p.sum()-1)<1e-10
            selected.setdefault(model,[]).append({'parameter':k,'mass':p.tolist()})
            if i+h<len(rows) and adjacent(i,i+h):
                y=rows[i+h][0]
                for kk,seq in candidates.items(): pending.append((i+h,h,model,kk,score(seq[h-1],y)))
                if i>=60: results.append({'date':dates[i],'horizon':h,'model':model,'parameter':k,'scores':score(p,y)})
    latest={'date':dates[i],'close':c,'rms':float(s),'models':selected}
summary=[]
for h in range(1,6):
    for model in 'ABCD':
        z=[r['scores'] for r in results if r['horizon']==h and r['model']==model]
        assert z
        summary.append(dict(horizon=h,model=model,n=len(z),nll=float(np.mean(z,axis=0)[0]),crps=float(np.mean(z,axis=0)[1]),coverage90=float(np.mean(z,axis=0)[2])))
report=dict(method='Expanding chronological selection by past NLL; first 60 origins warmup; fixed origin terrain; finite grid 20000–100000; B/C static equilibrium comparators; D split-step reflecting diffusion; overlapping horizons descriptive',sessions=len(rows),grid=x.tolist(),latest=latest,summary=summary,results=results)
(P/'density-stats.json').write_text(json.dumps(report,allow_nan=False))
print('DENSITY VALIDATION',len(rows),len(results))
print('DENSITY STATS',json.dumps(summary))
