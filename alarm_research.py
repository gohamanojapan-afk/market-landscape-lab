"""Stage 4: high sensitivity alarms with nested chronological policy selection."""
import json
from pathlib import Path
from collections import Counter
import numpy as np
from scipy.stats import binom
from integration_research import load, distribution
from precision_research import rates
P=Path('phase2')
TARGETS=[.90,.95,1.]
FAMILIES=['empirical','safety','conservative','atr','or']
def cutoff(v,target):
 v=np.sort(v)
 return float(v[len(v)-int(np.ceil(target*len(v)))]) if len(v) else 0.
def conservative(v,target,confidence):
 # Distribution-free lower tolerance bound on positive-class scores, conditional on iid.
 # If no order statistic meets confidence, use zero (always alarm).
 v=np.sort(v);n=len(v)
 ks=[k for k in range(1,n+1) if binom.sf(k-1,n,1-target)>=confidence]
 return float(v[max(ks)-1]) if ks else 0.
def candidates():
 return [('empirical',1.,0.)]+[('safety',s,0.) for s in [.1,.25,.5,.75]]+[('conservative',c,0.) for c in [.5,.8,.95]]+[('atr',s,0.) for s in [1.,1.25,1.5,2.]]+[('or',s,a) for s in [.25,.5,.75,1.] for a in [.25,.4,.564,.75,1.]]
def policy(c,target,y,p,x):
 pos=y==1;f,s,a=c
 t=cutoff(p[pos],target);d=None
 if f=='safety':t*=s
 elif f=='conservative':t=conservative(p[pos],target,s)
 elif f=='atr':
  t=None;d=float(-cutoff(-x[pos],target)*s) if pos.any() else 1e9
 elif f=='or':t*=s;d=a
 return dict(prob=t,atr=d)
def alarm(rule,p,x):
 return ((rule['prob'] is not None) and p>=rule['prob']) or ((rule['atr'] is not None) and x<=rule['atr'])
def choose(candidates,history,target):
 y=np.array([r['y'] for r in history]);res=[]
 for c in candidates:
  a=np.array([r['alarms'][c] for r in history]);m=rates(y,a.astype(float),.5)
  se=m['sensitivity'] or 0.;sp=m['specificity'] or 0.
  res.append((c,se,sp))
 # maximize specificity subject to empirical validation sensitivity; no qualifying candidate -> highest sensitivity.
 return max(res,key=lambda z:(z[1]>=target,z[2] if z[1]>=target else z[1],z[1] if z[1]>=target else z[2]))[0]
def oof(records):
 X=np.array([a[2][14] for a in records]);y=np.array([a[1] for a in records]);out=[]
 for j in range(30,len(y)):
  if y[:j].sum()<3:continue
  p=float(distribution(X[:j],X[j:j+1,:3],'normal',.75)[0])
  out.append(dict(date=records[j][0],y=int(y[j]),p=p,x=float(X[j,0]),train_n=j))
 return out
def run(records):
 obs=oof(records);configs=candidates();output={};deployment={}
 for target in TARGETS:
  history=[];daily=[]
  for j,r in enumerate(obs):
   if j<15:continue
   past=obs[:j];y=np.array([a['y'] for a in past]);p=np.array([a['p'] for a in past]);x=np.array([a['x'] for a in past])
   rules={c:policy(c,target,y,p,x) for c in configs};alarms={c:bool(alarm(v,r['p'],r['x'])) for c,v in rules.items()}
   if r['train_n']>=60 and len(history)>=15 and sum(a['y'] for a in history)>=1:
    best={f:choose([c for c in configs if c[0]==f],history,target) for f in FAMILIES}
    best['selected']=choose(configs,history,target)
    daily.append(dict(date=r['date'],y=r['y'],p=r['p'],atr14=r['x'],alarms={f:alarms[c] for f,c in best.items()},rules={f:rules[c] for f,c in best.items()},configs={f:list(c) for f,c in best.items()}))
   history.append(dict(y=r['y'],alarms=alarms))
  yy=np.array([a['y'] for a in daily]);summary={}
  for f in FAMILIES+['selected']:
   if not daily:continue
   m=rates(yy,np.array([a['alarms'][f] for a in daily],float),.5)
   m['achieved']=bool(m['sensitivity'] is not None and m['sensitivity']>=target)
   summary[f]=m
  y=np.array([a['y'] for a in obs]);p=np.array([a['p'] for a in obs]);x=np.array([a['x'] for a in obs])
  best=choose(configs,history,target)
  deployment[str(target)]=dict(config=list(best),rule=policy(best,target,y,p,x))
  output[str(target)]=dict(summary=summary,daily=daily,choices=dict(Counter(str(a['configs']['selected']) for a in daily)),ranking=[dict(config=list(c),**rates(np.array([a['y'] for a in history]),np.array([a['alarms'][c] for a in history],float),.5)) for c in configs])
 return dict(method='Fixed SMA14 normal scale .75; policy fit on prior OOF probabilities; selection on prior forward policy outcomes only; outer target not guaranteed; conservative tolerance bound assumes iid, not a market guarantee; post-selection research on reused history',candidates=len(configs),n=len(records),targets=output,deployment=deployment)
def selftest():
 y=np.array([0,1,1,0,1]);p=np.array([.1,.2,.4,.3,.5]);x=1-p
 for t in TARGETS:
  for c in candidates():
   r=policy(c,t,y,p,x);a=np.array([alarm(r,v,w) for v,w in zip(p,x)])
   assert a[y==1].mean()>=t
 assert conservative(np.array([.2,.3]),.9,.95)==0.
if __name__=='__main__':
 selftest();report=run(load());(P/'alarm-stats.json').write_text(json.dumps(report,allow_nan=False))
 print('ALARM RESULTS',json.dumps({k:v['summary'] for k,v in report['targets'].items()}))
