"""Stage 3: nested distribution and calibration research, opening to closing exit."""
import json
from pathlib import Path
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
from scipy.special import ndtr, expit, logit
from scipy.stats import t as student
from scipy.optimize import minimize
from precision_research import clip, loss, metrics, rates
P=Path('phase2')
def distribution(X,Z,f,scale,df=5):
 r=X[:,3];s=max(.01,float(np.sqrt(np.mean(r*r))))*scale
 l,h=Z[:,1],Z[:,2]
 if f=='normal':return clip(ndtr(-l/s)+ndtr(-h/s))
 if f=='student':
  s*=np.sqrt((df-2)/df)
  return clip(student.cdf(-l/s,df)+student.sf(h/s,df))
 # continuous split normal, shrunk asymmetry of left/right second moments
 neg=r[r<0];pos=r[r>=0];a=np.sqrt((np.sum(neg**2)+10*(s/scale)**2)/(len(neg)+10))*scale
 b=np.sqrt((np.sum(pos**2)+10*(s/scale)**2)/(len(pos)+10))*scale
 return clip(2*a/(a+b)*ndtr(-l/a)+2*b/(a+b)*ndtr(-h/b))
def bayes_adjust(p,x,oldp,oldx,y,strength):
 # local beta-binomial posterior mean; preserve individual boundary information via odds shift
 result=p.copy()
 for lo,hi in [(0,.25),(.25,.5),(.5,1),(1,np.inf)]:
  a=(oldx>=lo)&(oldx<hi);b=(x>=lo)&(x<hi)
  if a.any():
   prior=float(clip(oldp[a].mean()));post=(y[a].sum()+strength*prior)/(a.sum()+strength)
   result[b]=expit(logit(clip(p[b]))+logit(clip(post))-logit(prior))
 return clip(result)
def monotone_adjust(p,x,oldp,oldx,y,lam):
 # nonnegative probability slope and nonnegative near-boundary uplift
 A=np.column_stack([np.ones(len(y)),logit(clip(oldp)),np.maximum(0,1-oldx/.5)])
 Z=np.column_stack([np.ones(len(p)),logit(clip(p)),np.maximum(0,1-x/.5)])
 center=np.array([0.,1.,0.])
 def obj(w):
  s=A@w;d=w-center
  return float(np.sum(np.logaddexp(0,s)-y*s)+lam/2*(d@d)),A.T@(expit(s)-y)+lam*d
 res=minimize(obj,center,jac=True,method='L-BFGS-B',bounds=[(None,None),(0,None),(0,None)])
 if not res.success:raise RuntimeError(str(res.message))
 return clip(expit(Z@res.x))
def threshold90(y,p):
 # highest threshold among those meeting empirical sensitivity >= 90%; ties inclusive
 pos=np.sort(p[y==1])
 if not len(pos):return 0.
 return float(pos[len(pos)-int(np.ceil(.9*len(pos)))])
def load():
 rows=json.loads((P/'slope-stats.json').read_text())['rows']
 missing=json.loads((P/'manifest.json').read_text())['missing']
 now=datetime.now(ZoneInfo('Asia/Tokyo'));today=now.strftime('%Y%m%d')
 hist=[];records=[]
 for i,a in enumerate(rows):
  if a['date']>today or (a['date']==today and (now.hour,now.minute)<(15,45)):break
  if i and any(rows[i-1]['date']<d<a['date'] for d in missing):hist=[]
  b=a['open_basin']
  if len(hist)>=20 and b and 'y0' in a:
   z={}
   for n in [10,14,20]:
    atr=np.mean(hist[-n:]);l=(a['open']-b[0])/atr;h=(b[-1]-a['open'])/atr
    z[n]=[min(l,h),l,h,(a['close']-a['open'])/atr]
   records.append((a['date'],a['y0'],z))
  if a['tr'] is None:hist=[]
  else:hist.append(a['tr'])
 return records
def run(records):
 y=np.array([a[1] for a in records]);X={n:np.array([a[2][n] for a in records]) for n in [10,14,20]}
 base=[(n,'normal',s,0) for n in X for s in [.75,1,1.25,1.5]]
 base += [(n,'student',s,df) for n in X for s in [.75,1,1.25] for df in [3,5,10]]
 base += [(n,'asymmetric',s,0) for n in X for s in [.75,1,1.25]]
 ref=(14,'normal',.75,0)
 # calibration only on chronological out-of-fold predictions from reference
 cal=[(14,'bayes',v,0) for v in [2,5,10,20]]+[(14,'monotone',v,0) for v in [.5,2,5,10]]
 mix=[(14,'mixture',w,v) for w in [.25,.5,.75] for v in ['student','asymmetric','bayes','monotone']]
 configs=base+cal+mix;families=['normal','student','asymmetric','bayes','monotone','mixture']
 hist={c:[] for c in configs};scores={c:[] for c in configs};indices=[];daily=[]
 for j in range(len(y)):
  if j<30 or y[:j].sum()<3:continue
  current={}
  for c in base:
   n,f,s,df=c;z=X[n][j:j+1,:3]
   current[c]=float(distribution(X[n][:j],z,f,s,df)[0])
  # calibration starts after 15 genuinely forward reference forecasts; all candidate rankings share same start
  if len(indices)>=15:
   ix=np.array(indices);oldp=np.array(hist[ref]);oldx=X[14][ix,0];yy=y[ix];p=np.array([current[ref]]);x=X[14][j:j+1,0]
   for c in cal:
    fn=bayes_adjust if c[1]=='bayes' else monotone_adjust
    current[c]=float(fn(p,x,oldp,oldx,yy,c[2])[0])
   for c in mix:
    other=(14,c[3],.75,5 if c[3]=='student' else 0) if c[3] in ['student','asymmetric'] else (14,c[3],5 if c[3]=='bayes' else 2,0)
    current[c]=(1-c[2])*current[ref]+c[2]*current[other]
   # require at least 15 common matured predictions and 60 initial observations
   if j>=60 and y[:j].sum()>=5 and len(scores[ref])>=15:
    best={f:min((c for c in configs if c[1]==f),key=lambda c:np.mean(scores[c])) for f in families}
    best['selected']=min(best.values(),key=lambda c:np.mean(scores[c]));best['fixed_normal']=ref
    # same candidate-specific past OOF period for every family
    past=y[np.array(indices[-len(scores[ref]):])]
    p={k:current[c] for k,c in best.items()}
    th={k:threshold90(past,np.array(hist[c][-len(past):])) for k,c in best.items()}
    daily.append(dict(date=records[j][0],y=int(y[j]),atr14=float(x[0]),prior=float((y[:j].sum()+.5)/(j+1)),p=p,threshold=th,config={k:list(c) for k,c in best.items()}))
   for c in configs:scores[c].append(float(loss(y[j],current[c])))
  indices.append(j)
  for c,p in current.items():hist[c].append(p)
 if not daily:raise ValueError('insufficient common outer observations')
 yy=np.array([a['y'] for a in daily]);x=np.array([a['atr14'] for a in daily]);prior=np.array([a['prior'] for a in daily]);summary={}
 for k in daily[0]['p']:
  p=np.array([a['p'][k] for a in daily]);th=np.array([a['threshold'][k] for a in daily])
  summary[k]=metrics(yy,p,prior,x,p>=th)
  summary[k]['low_logloss']=float(loss(yy[x<.25],p[x<.25]).mean()) if np.any(x<.25) else None
  summary[k]['sensitivity90_achieved']=bool(summary[k]['sensitivity'] is not None and summary[k]['sensitivity']>=.9)
 ranking=sorted([dict(config=list(c),inner_logloss=float(np.mean(scores[c]))) for c in configs],key=lambda a:a['inner_logloss'])
 return dict(method='Past-only common SMA20 cohort; normal/student/split-normal; calibrators train on earlier OOF reference predictions; all ranking losses share dates; threshold maximizes specificity with historical sensitivity >=90%, not guaranteed outer; research retrospectively chosen after stage2',n=len(y),exits=int(y.sum()),summary=summary,ranking=ranking,choices=dict(Counter(str(a['config']['selected']) for a in daily)),daily=daily)
def selftest():
 x=np.linspace(.01,2,80);X=np.column_stack([x,x,x+1,np.sin(x*4)])
 for f in ['normal','student','asymmetric']:
  p=distribution(X,X[:,:3],f,1,5)
  assert np.all((p>0)&(p<1)) and np.all(np.diff(p)<=1e-9)
 y=(x<.3).astype(int);p=distribution(X,X[:,:3],'normal',1)
 for fn in [bayes_adjust,monotone_adjust]:
  q=fn(p,x,p,x,y,5);assert np.all(np.isfinite(q)) and np.all((q>0)&(q<1))
 q=np.arange(20)/20;z=np.ones(20,int);assert abs(np.mean(q>=threshold90(z,q))-.9)<1e-9
if __name__=='__main__':
 selftest();report=run(load())
 (P/'integration-stats.json').write_text(json.dumps(report,allow_nan=False))
 print('INTEGRATION RESULTS',json.dumps(report['summary']))
