"""Daily terrain indicators: behavioral proxies, not dealer gamma."""
import json
from pathlib import Path
import numpy as np
from scipy.special import ndtr
from scipy.stats import rankdata
P=Path('phase2')
m=json.loads((P/'manifest.json').read_text())
dates=sorted(d for ds in m['months'].values() for d in ds)
x=np.arange(20000,100001,100)
def contiguous(i,j): return not any(dates[i]<d<dates[j] for d in m['missing'])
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
    j=np.searchsorted(x,c)
    peaks=np.where((u[1:-1]<u[:-2])&(u[1:-1]<=u[2:]))[0]+1
    left=peaks[peaks<j]; right=peaks[peaks>=j]
    b=None
    if len(left) and len(right):
        L,R=left[-1],right[0]; Z=L+np.argmax(u[L:R+1])
        if L<Z<R: b=(int(x[L]),int(x[R]),int(x[Z]))
    prev=rows[-1] if i and contiguous(i-1,i) else None
    ret=np.log(c/prev['c']) if prev else None
    tr=max(h-l,abs(h-prev['c']),abs(l-prev['c']))/prev['c'] if prev else None
    hist=rows[max(0,i-19):i]
    rr=[z['ret'] for z in hist if z['ret'] is not None]+([ret] if ret is not None else [])
    tt=[z['tr'] for z in hist if z['tr'] is not None]+([tr] if tr is not None else [])
    hv=max(.0001,float(np.sqrt(np.mean(np.square(rr))))) if len(rr)>=5 else None
    atr=float(np.mean(tt)) if len(tt)>=5 else None
    change=float(np.mean(abs(u-prev['u']))) if prev else None
    f=None
    if b and hv and atr and change is not None:
        L,R,Z=b; z=(Z-20000)//100; li=(L-20000)//100; ri=(R-20000)//100
        curv=max(0.,float((2*u[z]-u[z-1]-u[z+1])*100))
        barrier=float(min(u[z]-u[li],u[z]-u[ri]))
        near=float(groups[min(groups)].sum()/max(raw.sum(),1))
        shift=abs(Z-prev['b'][2])/1000 if prev['b'] else 0.
        f=[abs(c-Z)/(c*hv),curv,barrier,(R-L)/(c*hv),near,change,shift]
    rows.append(dict(date=d,c=c,ret=ret,tr=tr,hv=hv,atr=atr,u=u,b=b,f=f,change=change))
def target(i,h):
    a=rows[i]; future=rows[i+1:i+h+1]
    L,R,Z=a['b']; scale=a['c']*a['hv']
    rv=float(np.sqrt(np.mean([z['ret']**2 for z in future])))
    # Pin: all future closes within half daily RMS of fixed valley.
    pin=float(all(abs(z['c']-Z)<=.5*scale for z in future))
    # Behavioral damping: future RV below origin HV and endpoint closer to valley.
    damp=float(rv<a['hv'] and abs(future[-1]['c']-Z)<abs(a['c']-Z))
    exit=float(any(z['c']<L or z['c']>R for z in future))
    unstable=float(any(z['b'] is None or abs(z['b'][2]-Z)>1000 for z in future))
    return np.array([np.log(max(rv,1e-6)/a['hv']),pin,damp,unstable,exit])
names=['VPI','GPI','GRI','TII','BRI']
def design(i,terrain):
    a=rows[i]; base=[np.log(a['hv']),np.log(a['atr']),abs(a['ret'] or 0)/a['hv']]
    return base+(a['f'] if terrain else [])
def fit(train,i,h,terrain):
    X=np.array([design(j,terrain) for j in train]); y=np.array([target(j,h) for j in train])
    mu=X.mean(0); sd=np.maximum(X.std(0),1e-6)
    X=np.column_stack([np.ones(len(X)),np.clip((X-mu)/sd,-5,5)])
    q=np.r_[1,np.clip((np.array(design(i,terrain))-mu)/sd,-5,5)]
    reg=np.diag([0]+[20]*(X.shape[1]-1))
    beta=np.linalg.solve(X.T@X+reg,X.T@y)
    p=q@beta; p[1:]=np.clip(p[1:],0,1)
    return p
results=[]; daily=[]
for h in (1,5):
    eligible=[i for i in range(len(rows)-h) if rows[i]['f'] is not None and contiguous(i,i+h)]
    # fixed phase for evaluation; daily display predictions use same matured training subset.
    trainpool=[i for i in eligible if i%h==0]
    for i in range(60,len(rows)):
        if rows[i]['f'] is None: continue
        train=[j for j in trainpool if j+h<=i]
        if len(train)<10: continue
        assert all(j+h<=i for j in train)
        a=fit(train,i,h,False); b=fit(train,i,h,True)
        assert np.isfinite(b).all()
        daily.append(dict(date=dates[i],horizon=h,baseline=a.tolist(),prediction=b.tolist(),indicators=[float(100*ndtr(b[0])),float(100*b[1]),float(200*b[2]-100),float(100*b[3]),float(100*b[4])]))
        if i in trainpool: results.append(dict(date=dates[i],horizon=h,actual=target(i,h).tolist(),baseline=a.tolist(),prediction=b.tolist()))
summary=[]
for h in (1,5):
    z=[r for r in results if r['horizon']==h]; assert z
    y=np.array([r['actual'] for r in z])
    for model in ('baseline','prediction'):
        p=np.array([r[model] for r in z])
        for k,name in enumerate(names):
            err=float(np.mean((p[:,k]-y[:,k])**2))
            auc=None
            if k and 0<y[:,k].sum()<len(y):
                n=y[:,k].sum(); auc=float((rankdata(p[:,k])[y[:,k]==1].sum()-n*(n+1)/2)/(n*(len(y)-n)))
            summary.append(dict(horizon=h,model=model,indicator=name,n=len(z),mse=err,auc=auc))
report=dict(sessions=len(rows),names=names,method='Fixed ridge 20; training-only standardization; matured labels; nonoverlapping fixed-phase evaluation; ATR/HV/absolute return baseline; VPI normal-CDF transform of predicted log RV/HV, not probability; GRI behavioral damping score not gamma sign; GPI close-based pin proxy; TII valley shift >1000 or disappearance; BRI fixed basin exit; clipped linear probability scores not calibrated; no intraday or signed dealer data',daily=daily,summary=summary,results=results)
(P/'indicator-stats.json').write_text(json.dumps(report,allow_nan=False))
print('INDICATOR VALIDATION',len(rows),len(results),len(daily))
print('INDICATOR STATS',json.dumps(summary))

# Prospective alarm comparison: fixed thresholds, no retrospective tuning.
# Event: next-day absolute return >= 2 times origin HV, defined at prior close.
# Match alarms in the preceding five observed contiguous sessions; report false alarms too.
lead=[]
pred={d['date']:d for d in daily if d['horizon']==1}
events=[i for i in range(61,len(rows)) if contiguous(i-1,i) and rows[i-1]['hv'] and abs(rows[i]['ret'])>=2*rows[i-1]['hv']]
for name in ('VPI','TII','ATR','HV'):
    alarms=set()
    for i in range(60,len(rows)-1):
        a=rows[i]; old=rows[i-5]
        if a['date'] not in pred or not contiguous(i-5,i): continue
        if name=='VPI': flag=pred[a['date']]['indicators'][0]>=60
        elif name=='TII': flag=pred[a['date']]['indicators'][3]>=50
        else:
            key=name.lower()
            flag=bool(old[key] and a[key] and a[key]>=1.2*old[key])
        if flag: alarms.add(i)
    matched=[]
    for e in events:
        candidates=[e-i for i in alarms if 1<=e-i<=5 and contiguous(i,e)]
        if candidates: matched.append(max(candidates))
    evaluable=[i for i in alarms if i+5<len(rows) and contiguous(i,i+5)]
    hits=sum(any(i<e<=i+5 for e in events) for i in evaluable)
    lead.append(dict(indicator=name,events=len(events),detected=len(matched),mean_lead=float(np.mean(matched)) if matched else None,alarms=len(evaluable),false_alarms=len(evaluable)-hits))
report['lead_time']=lead
report['lead_method']='Fixed exploratory thresholds VPI>=60, TII>=50, ATR/HV +20% over five sessions; shock abs return >=2 prior HV; earliest alarm in preceding five sessions; unequal alarm rates; overlapping events descriptive, not proof of lead superiority.'
(P/'indicator-stats.json').write_text(json.dumps(report,allow_nan=False))
print('INDICATOR LEAD',json.dumps(lead))
