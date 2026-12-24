import json,numpy as np,collections
from sklearn.tree import DecisionTreeClassifier,export_text
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold
D=json.load(open('f.json'));K=['share','rel','nested','holds','holdsRing','sib','wall','edge','compact','width','main','cx','cy','top','off','n','ns','sibrel','w','hh']
def multi(s):return {n:x for n,x in D[s].items() if x['n']>1 and x.get('mode')=='hole-wash' and any(x['wash']) and len(x['wash'])==x['n']}
def score(ic,f):return np.mean([list(map(int,f(x['rows'])))==x['wash'] for x in ic.values()])
def iou(ic,f):
  o=[]
  for x in ic.values():
    p=f(x['rows']);a=[r['a'] for r in x['rows']];u=sum(q for q,i,j in zip(a,p,x['wash']) if i or j);o.append(sum(q for q,i,j in zip(a,p,x['wash']) if i and j)/u if u else 0)
  return np.mean(np.array(o)>.9)
def largest(R):m=max(r['a'] for r in R);return [r['a']==m for r in R]
def smallest(R):m=min(r['a'] for r in R);return [r['a']==m for r in R]
R={'all':lambda R:[1]*len(R),'largest':largest,'smallest':smallest,'main body':lambda R:[r['main']>.99 for r in R],'not nested':lambda R:[not r['nested'] for r in R]}
for s in D:
  ic=multi(s);print('\n==',s,len(ic),'multi-face icons; exact match / area match');[print(f'  {k:12s} {score(ic,f):.3f} {iou(ic,f):.3f}') for k,f in R.items()]
  X=[];y=[];g=[];w=[]
  for n,x in ic.items():
    for r,t in zip(x['rows'],x['wash']):X.append([r[k] for k in K]);y.append(t);g.append(n.split('-')[0]);w.append(n)
  X=np.array(X);y=np.array(y);w=np.array(w)
  for nm,M in [('tree d4',DecisionTreeClassifier(max_depth=4,min_samples_leaf=15,random_state=0)),('forest',RandomForestClassifier(200,min_samples_leaf=2,n_jobs=4,random_state=0))]:
    p=np.zeros(len(y))
    for a,b in GroupKFold(5).split(X,y,g):M.fit(X[a],y[a]);p[b]=M.predict_proba(X[b])[:,1]
    ok=0
    for n in ic:
      q=p[w==n]>.5
      if not q.any():q=p[w==n]==p[w==n].max()
      ok+=list(q.astype(int))==ic[n]['wash']
    print(f'  {nm:12s} {ok/len(ic):.3f}  (icons from unseen families)')
    M.fit(X,y)
    if nm=='forest':print('   signals:',', '.join(f'{K[i]} {M.feature_importances_[i]:.2f}' for i in np.argsort(-M.feature_importances_)[:8]))
# do the two sets of designers agree? same name, same number of faces, faces matched by area rank + position
L,P=multi('lucide'),multi('phosphor');alias={'house':'house','user':'user'};same=[n for n in L if n in P and L[n]['n']==P[n]['n']]
ok=[];no=[]
for n in same:
  def key(x):return [t for _,t in sorted(zip([(-r['a']) for r in x['rows']],x['wash']))]
  (ok if key(L[n])==key(P[n]) else no).append(n)
print('\nsame name + same face count:',len(same),'designers agree',len(ok),'disagree:',' '.join(no)[:600])
# roles
def role(r):
  if r['nested']:return 'nested part'
  if r['sib'] and r['wall']>.12:return 'compartment, main' if r['sibrel']>=1 else 'compartment, minor'
  if r['main']<.6:return 'separate small part'
  return 'body holding a mark' if r['holds'] else 'plain body'
for s in D:
  c=collections.defaultdict(lambda:[0,0])
  for x in multi(s).values():
    for r,t in zip(x['rows'],x['wash']):c[role(r)][0]+=t;c[role(r)][1]+=1
  print(s,{k:f'{a}/{b} {a/b:.0%}' for k,(a,b) in c.items()})
