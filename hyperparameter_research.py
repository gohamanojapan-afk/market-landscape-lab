import json
from pathlib import Path
import numpy as np
from scipy.special import expit
from scipy.optimize import minimize
from scipy.stats import rankdata
P=Path('phase2')
src=json.loads((P/'slope-stats.json').read_text())
rows=src['rows']
features={}
for n in [5,10,14,20,30,40,60]:
 for mode in ['SMA','EMA','Wilder']:
  v=None; hist=[]; vals=[]
  for a in rows:
   vals.append(a['open_scores']['absolute']/v if v and a['open_scores'] else None)
   tr=a['tr']
   if tr is None: hist=[];v=None;continue
   hist.append(tr)
   if len(hist)==n:v=np.mean(hist)
   elif len(hist)>n:v=np.mean(hist[-n:]) if mode=='SMA' else v+(tr-v)*(2/(n+1) if mode=='EMA' else 1/n)
  features[n,mode]=vals
# Separate short and long common cohorts to avoid losing all warmup observations.
def run(periods):
 keys=[k for k in features if k[0] in periods]
 idx=[i for i,a in enumerate(rows) if 'y0' in a and all(features[k][i] is not None for k in keys)]
 y=np.array([rows[i]['y0'] for i in idx]); dates=[rows[i]['date'] for i in idx]
 def transform(x,t):
  return {'linear':lambda:x,'log':lambda:np.log(x+.01),'sqrt':lambda:np.sqrt(x),'inverse':lambda:1/(x+.05)}[t]()
 configs=[(n,m,t,l) for n,m in keys for t in ['linear','log','sqrt','inverse'] for l in [.01,.1,.5,1,2,4,8,16]]
 X={c:transform(np.array([features[c[:2]][i] for i in idx]),c[2]) for c in configs}
 def predict(c,j,k):
  x=X[c][:j]; mu=x.mean();sd=max(x.std(),1e-8); z=(x-mu)/sd; yy=y[:j]; lam=c[3]
  def fun(w):
   a,b=w;s=a+b*z;p=expit(s);e=p-yy
   return np.sum(np.logaddexp(0,s)-yy*s)+lam*b*b/2+.05*a*a,np.array([e.sum()+.1*a,e@z+lam*b])
  w=minimize(fun,[0.,0.],jac=True,method='BFGS').x
  return float(expit(w[0]+w[1]*(X[c][k]-mu)/sd))
 baseline=(20,'SMA','linear',4)
 if baseline not in X:return dict(n=len(y),error='baseline unavailable')
 inner={c:[] for c in configs}; out=[]; choices={}
 for j in range(len(y)):
  if j<30 or y[:j].sum()<3:continue
  eligible=[c for c in configs if len(inner[c])>=15]
  if j>=60 and y[:j].sum()>=5 and eligible:
   best=min(eligible,key=lambda c:np.mean(inner[c]))
   p=predict(best,j,j); q=predict(baseline,j,j)
   out.append(dict(date=dates[j],y=int(y[j]),p=p,baseline=q,prior=float((y[:j].sum()+.5)/(j+1)),config=list(best)))
   choices[str(best)]=choices.get(str(best),0)+1
  for c in configs:
   p=np.clip(predict(c,j,j),1e-10,1-1e-10)
   inner[c].append(float(-y[j]*np.log(p)-(1-y[j])*np.log1p(-p)))
 def metrics(k):
  yy=np.array([a['y'] for a in out]);p=np.array([a[k] for a in out]);n=yy.sum();m=len(yy)-n
  if not len(yy):return None
  b=float(np.mean((p-yy)**2));ref=np.mean((np.array([a['prior'] for a in out])-yy)**2)
  return dict(auc=float((rankdata(p)[yy==1].sum()-n*(n+1)/2)/(n*m)) if n and m else None,brier=b,bss=float(1-b/ref),logloss=float(-np.mean(yy*np.log(np.clip(p,1e-10,1))+(1-yy)*np.log(np.clip(1-p,1e-10,1)))))
 ranking=sorted([dict(config=list(c),inner_logloss=float(np.mean(v))) for c,v in inner.items() if v],key=lambda a:a['inner_logloss'])
 return dict(n=len(y),exits=int(y.sum()),outer_n=len(out),selected=metrics('p'),baseline=metrics('baseline'),choices=choices,ranking=ranking[:20],daily=out)
report=dict(sessions=len(rows),method='Past-only ATR, reset on missing TR; expanding nested sequential selection by inner log loss; rankings descriptive not independent test',short=run([5,10,14,20]),long=run([5,10,14,20,30,40,60]))
(P/'hyperparameter-stats.json').write_text(json.dumps(report,allow_nan=False))
print('HYPERPARAMETER RESULTS',json.dumps({k:{a:b for a,b in v.items() if a!='daily'} for k,v in report.items() if isinstance(v,dict)}))
