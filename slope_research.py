import json
from pathlib import Path
import numpy as np
P=Path('phase2')
m=json.loads((P/'manifest.json').read_text())
dates=sorted(d for ds in m['months'].values() for d in ds)
x=np.arange(20000,100001,100)
rows=[]
def gap(a,b): return any(a<d<b for d in m['missing'])
def basin(u,s):
    peaks=np.where((u[1:-1]<u[:-2])&(u[1:-1]<=u[2:]))[0]+1
    l=peaks[x[peaks]<s]; r=peaks[x[peaks]>s]
    if not len(l) or not len(r) or s in x[peaks]: return None
    L,R=l[-1],r[0]; Z=L+np.argmax(u[L:R+1])
    if not L<Z<R: return None
    g=abs(np.gradient(u,100))
    # Ties: closest to respective summit; exclude endpoints.
    if Z-L<2 or R-Z<2: return None
    I=L+1+np.argmax(g[L+1:Z]); J=R-1-np.argmax(g[Z+1:R][::-1])
    if min(g[I],g[J])<=0: return None
    return [int(x[k]) for k in (L,I,Z,J,R)]
def scores(b,s,atr):
    if b is None:return None
    l,i,z,j,r=b
    dl=100*(s-l)/(i-l); dr=100*(r-s)/(r-j); d=min(s-l,r-s)
    return dict(left=dl,right=dr,slope=min(dl,dr),absolute=d,relative=100*d/s,atr=d/atr if atr else None)
for k,d in enumerate(dates):
    p=P/d[:6]/d
    a=json.loads(p.with_suffix('.json').read_text())
    u=np.fromfile(p.with_suffix('.bin'),dtype='<f4').reshape(-1,801)[[s.startswith('1000:') for s in a['keys']]].sum(axis=0,dtype=float)
    o,h,l,c=a['prices']
    prev=rows[-1] if k and not gap(dates[k-1],d) else None
    tr=max(h-l,abs(h-prev['close']),abs(l-prev['close'])) if prev else None
    hist=[v['tr'] for v in rows[-20:]]
    atr0=float(np.mean(hist)) if len(hist)==20 and all(v is not None for v in hist) and prev else None
    hist1=(hist+[tr])[-20:]
    atr1=float(np.mean(hist1)) if len(hist1)==20 and all(v is not None for v in hist1) else None
    bo,bc=basin(u,o),basin(u,c)
    rows.append(dict(date=d,open=o,close=c,tr=tr,open_basin=bo,close_basin=bc,open_scores=scores(bo,o,atr0),close_scores=scores(bc,c,atr1)))
def roc(pairs):
    y=np.array([a[2] for a in pairs]); s=np.array([a[1] for a in pairs]); Pn=int(y.sum()); N=len(y)-Pn
    if not Pn or not N:return None
    pts=[dict(t=None,tpr=0.,fpr=0.)]
    for t in sorted(set(s)):
        tp=int(sum((s<=t)&(y==1))); fp=int(sum((s<=t)&(y==0)))
        pts.append(dict(t=float(t),tpr=tp/Pn,fpr=fp/N))
    best=max(pts[1:],key=lambda a:a['tpr']-a['fpr'])
    auc=float(np.trapezoid([a['tpr'] for a in pts],[a['fpr'] for a in pts]))
    return dict(auc=auc,cutoff=best['t'],roc=pts,**metrics(y,s<=best['t']))
def metrics(y,p):
    tp=int(sum(p&(y==1)));fp=int(sum(p&(y==0)));tn=int(sum(~p&(y==0)));fn=int(sum(~p&(y==1)))
    div=lambda a,b:a/b if b else None
    se=div(tp,tp+fn);sp=div(tn,tn+fp)
    return dict(n=len(y),tp=tp,fp=fp,tn=tn,fn=fn,sensitivity=se,specificity=sp,youden=se+sp-1 if se is not None and sp is not None else None,ppv=div(tp,tp+fp),npv=div(tn,tn+fn))
out=[]
for origin,h in [('open',0)]+[('close',h) for h in range(1,6)]:
    samples=[]
    for k,a in enumerate(rows):
        b=a[origin+'_basin']; sc=a[origin+'_scores']
        if b is None or k+h>=len(rows) or any(gap(dates[j-1],dates[j]) for j in range(k+1,k+h+1)):continue
        y=int(any(not b[0]<=rows[j]['close']<=b[-1] for j in (range(k+1,k+h+1) if h else [k])))
        a['y'+str(h)]=y
        samples.append((k,sc,y))
    for common in (False,True):
        for name in ('slope','absolute','relative','atr'):
            pairs=[(k,s[name],y) for k,s,y in samples if s[name] is not None and (not common or s['atr'] is not None)]
            res=roc(pairs)
            if res is None:continue
            wf=[]
            for k,s,y in pairs:
                train=[a for a in pairs if a[0]+h<k]
                if len(train)<60 or sum(a[2] for a in train)<5:continue
                fit=roc(train)
                if fit:wf.append((y,s<=fit['cutoff'],fit['cutoff']))
            res['walkforward']=metrics(np.array([a[0] for a in wf]),np.array([a[1] for a in wf],dtype=bool)) if wf else None
            res['wf_cutoffs']=[a[2] for a in wf]
            if name=='slope':
                edges=[-np.inf,25,50,75,100,125,150,200,np.inf]
                res['bins']=[dict(label=str(lo)+' to '+str(hi),n=sum(lo<s<=hi for _,s,y in pairs),exits=sum(y for _,s,y in pairs if lo<s<=hi)) for lo,hi in zip(edges,edges[1:])]
            out.append(dict(origin=origin,horizon=h,model=name,common=common,**res))
report=dict(method='Sigma1000 all maturities; separate origin basins; centered difference interior maxima, ties nearest summit; strict close outside fixed boundaries; ATR20 prior closes for open, current for close; walkforward cutoff trained on strictly matured earlier dates, min60 and 5 exits; overlapping horizons descriptive',sessions=len(rows),rows=rows,summary=out)
(P/'slope-stats.json').write_text(json.dumps(report,allow_nan=False))
print('SLOPE VALIDATION',len(rows),len(out))
print('SLOPE STATS',json.dumps([{k:v for k,v in a.items() if k not in ('roc','wf_cutoffs','bins')} for a in out]))
