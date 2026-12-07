"""Stage 2: chronological, nested probability model selection."""
import json
from pathlib import Path
from collections import Counter
import numpy as np
from scipy.special import expit, ndtr, log_ndtr
from scipy.optimize import minimize
from scipy.stats import rankdata
P=Path('phase2')
EPS=1e-9
def clip(p): return np.clip(p,EPS,1-EPS)
def loss(y,p):
 p=clip(p);return -y*np.log(p)-(1-y)*np.log1p(-p)
def transform(x,t):
 return {'linear':lambda:x,'sqrt':lambda:np.sqrt(x),'log':lambda:np.log(x+.01)}[t]()
def fit(c,X,y):
 n,f,t,l=c
 # columns: nearest distance, left distance, right distance, realized normalized move
 if f=='normal':
  scale=max(.01,np.sqrt(np.mean(X[:,3]**2)))
  scale*=l
  return lambda Z:clip(ndtr(-Z[:,1]/scale)+ndtr(-Z[:,2]/scale))
 if f=='bayes':
  edges=np.array([0,.25,.5,1,2,np.inf])
  b=np.searchsorted(edges[1:],X[:,0],side='right')
  prior=(y.sum()+.5)/(len(y)+1)
  k=np.bincount(b,weights=y,minlength=5)+l*prior
  w=np.bincount(b,minlength=5)+l
  # pool adjacent violations, decreasing posterior bin means
  blocks=[]
  for i in range(5):
   blocks.append([i,i,k[i],w[i]])
   while len(blocks)>1 and blocks[-2][2]/blocks[-2][3]<blocks[-1][2]/blocks[-1][3]:
    a,d=blocks[-2:];blocks[-2:]=[[a[0],d[1],a[2]+d[2],a[3]+d[3]]]
  p=np.zeros(5)
  for a,b,k,w in blocks:p[a:b+1]=k/w
  return lambda Z:clip(p[np.searchsorted(edges[1:],Z[:,0],side='right')])
 def basis(Z):
  x=transform(Z[:,0],t)
  return np.column_stack([x,*[np.maximum(x-transform(np.array([v]),t)[0],0) for v in [.25,.5,1]]]) if f=='monotone' else x[:,None]
 B=basis(X);mu=B.mean(0);sd=np.maximum(B.std(0),1e-8)
 A=np.column_stack([np.ones(len(B)),(B-mu)/sd])
 penalty=np.array([.1]+[l]*B.shape[1])
 def objective(w):
  s=A@w
  if f=='probit':
   lp=log_ndtr(s);ln=log_ndtr(-s)
   logphi=-s*s/2-.5*np.log(2*np.pi)
   g=np.where(y==1,-np.exp(logphi-lp),np.exp(logphi-ln))
   v=-np.sum(np.where(y==1,lp,ln))
  else:
   g=expit(s)-y;v=np.sum(np.logaddexp(0,s)-y*s)
  return v+.5*np.sum(penalty*w*w),A.T@g+penalty*w
 bounds=[(None,None)]+[(None,0)]*B.shape[1] if f=='monotone' else None
 res=minimize(objective,np.zeros(A.shape[1]),jac=True,method='L-BFGS-B' if bounds else 'BFGS',bounds=bounds)
 if not np.all(np.isfinite(res.x)):raise ValueError('nonfinite coefficients')
 w=res.x
 return lambda Z:clip((ndtr if f=='probit' else expit)(w[0]+((basis(Z)-mu)/sd)@w[1:]))
def rates(y,p,t):
 a=p>=t;tp=int(sum(a&(y==1)));fp=int(sum(a&(y==0)));tn=int(sum(~a&(y==0)));fn=int(sum(~a&(y==1)))
 div=lambda a,b: a/b if b else None
 return dict(tp=tp,fp=fp,tn=tn,fn=fn,sensitivity=div(tp,tp+fn),specificity=div(tn,tn+fp),ppv=div(tp,tp+fp),npv=div(tn,tn+fn))
def threshold(y,p):
 if len(set(y))<2:return .5
 return max(np.unique(p),key=lambda t:np.mean(p[y==1]>=t)+np.mean(p[y==0]<t))
def metrics(y,p,base,x,alarms):
 n=int(y.sum());m=len(y)-n
 b=float(np.mean((p-y)**2));ref=float(np.mean((base-y)**2))
 cal=[]
 for lo,hi in zip([0,.05,.1,.2,.4,.6,.8],[.05,.1,.2,.4,.6,.8,1.01]):
  a=(p>=lo)&(p<hi)
  if a.any():cal.append(dict(lo=lo,hi=hi,n=int(a.sum()),mean=float(p[a].mean()),rate=float(y[a].mean())))
 a=x<.25
 return dict(n=len(y),exits=n,auc=float((rankdata(p)[y==1].sum()-n*(n+1)/2)/(n*m)) if n and m else None,brier=b,bss=1-b/ref if ref else None,logloss=float(loss(y,p).mean()),calibration=cal,low=dict(n=int(a.sum()),observed=float(y[a].mean()),predicted=float(p[a].mean()),brier=float(np.mean((p[a]-y[a])**2))) if a.any() else None,**rates(y,alarms.astype(float),.5))
def main():
 rows=json.loads((P/'slope-stats.json').read_text())['rows']
 missing=json.loads((P/'manifest.json').read_text())['missing']
 hist=[]; records=[]
 periods=list(range(10,21))
 for i,a in enumerate(rows):
  if i and any(rows[i-1]['date']<d<a['date'] for d in missing):hist=[]
  b=a['open_basin']
  if len(hist)>=20 and b and 'y0' in a:
   z={}
   for n in periods:
    atr=np.mean(hist[-n:]);left=(a['open']-b[0])/atr;right=(b[-1]-a['open'])/atr
    z[n]=[min(left,right),left,right,(a['close']-a['open'])/atr]
   records.append((a['date'],a['y0'],z))
  if a['tr'] is None:hist=[]
  else:hist.append(a['tr'])
 y=np.array([a[1] for a in records]);X={n:np.array([a[2][n] for a in records]) for n in periods}
 configs=[(n,f,t,l) for n in periods for f in ['logistic','probit'] for t in ['linear','sqrt','log'] for l in [.001,.003,.01,.03,.05,.1,.2,.3,.5]]
 configs += [(n,'monotone','sqrt',l) for n in [10,14,20] for l in [.01,.1,.5,2]]
 configs += [(n,'bayes','linear',l) for n in [10,14,20] for l in [1,3,10]]
 configs += [(n,'normal','linear',l) for n in [10,14,20] for l in [.75,1,1.25,1.5]]
 baseline=(20,'logistic','linear',4);configs.append(baseline)
 families=['logistic','probit','monotone','bayes','normal']
 predictions={c:[] for c in configs};scores={c:[] for c in configs}; inner_y=[];daily=[]
 for j in range(len(y)):
  if j<30 or y[:j].sum()<3:continue
  current={}
  for c in configs:
   # do not pass realized move into inference
   z=X[c[0]][j:j+1].copy();z[:,3]=0
   current[c]=float(fit(c,X[c[0]][:j],y[:j])(z)[0])
  if j>=60 and y[:j].sum()>=5 and len(inner_y)>=15:
   best={f:min((c for c in configs if c[1]==f and c!=baseline),key=lambda c:np.mean(scores[c])) for f in families}
   best['selected']=min(best.values(),key=lambda c:np.mean(scores[c]));best['baseline']=baseline
   p={k:current[c] for k,c in best.items()}
   t={k:float(threshold(np.array(inner_y),np.array(predictions[c]))) for k,c in best.items()}
   daily.append(dict(date=records[j][0],y=int(y[j]),atr14=float(X[14][j,0]),prior=float((y[:j].sum()+.5)/(j+1)),p=p,threshold=t,config={k:list(c) for k,c in best.items()}))
  inner_y.append(int(y[j]))
  for c in configs:
   predictions[c].append(current[c]);scores[c].append(float(loss(y[j],current[c])))
 assert daily
 yy=np.array([a['y'] for a in daily]);prior=np.array([a['prior'] for a in daily]);x=np.array([a['atr14'] for a in daily])
 summary={}
 for k in daily[0]['p']:
  p=np.array([a['p'][k] for a in daily]);t=np.array([a['threshold'][k] for a in daily])
  summary[k]=metrics(yy,p,prior,x,p>=t)
 ranking=sorted([dict(config=list(c),inner_logloss=float(np.mean(scores[c]))) for c in configs],key=lambda a:a['inner_logloss'])
 c=tuple(ranking[0]['config']);grid=np.linspace(0,3,121)
 # conditional normal curve: other boundary fixed at median historical farther distance, at least nearest
 far=float(np.median(np.maximum(X[c[0]][:,1],X[c[0]][:,2])))
 z=np.column_stack([grid,grid,np.maximum(grid,far),np.zeros(len(grid))])
 curve=fit(c,X[c[0]],y)(z);old=fit(baseline,X[20],y)(z)
 report=dict(method='Sequential inner logloss, strictly prior outcomes; common SMA20 cohort; low subset fixed SMA14 ratio; normal zero mean RMS scale; beta-binomial empirical Bayes pooled posterior means; full history ranking and curves descriptive, not outer test',n=len(y),exits=int(y.sum()),summary=summary,daily=daily,ranking=ranking,choices=dict(Counter(str(a['config']['selected']) for a in daily)),curve_config=list(c),curve_far=far,curve=[dict(x=float(a),p=float(b),baseline=float(d)) for a,b,d in zip(grid,curve,old)])
 (P/'precision-stats.json').write_text(json.dumps(report,allow_nan=False))
 print('PRECISION RESULTS',json.dumps(summary))
if __name__=='__main__':main()
