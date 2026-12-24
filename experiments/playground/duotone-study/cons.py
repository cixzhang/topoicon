import json,numpy as np,itertools,collections
D=json.load(open('f.json'))
def multi(s):return {n:x for n,x in D[s].items() if x['n']>1 and x.get('mode')=='hole-wash' and any(x['wash']) and len(x['wash'])==x['n']}
for s in D:
  ic=multi(s);e=[0,0];a=collections.Counter();ne=collections.Counter();sh=[];rnd=[]
  for x in ic.values():
    W=x['wash'];R=x['rows'];T=sum(r['a'] for r in R);sh.append(sum(r['a'] for r,w in zip(R,W) if w)/T)
    for i,r in enumerate(R):
      for j in r['eq']:
        if j>i:e[W[i]==W[j]]+=1;p=np.mean(W);rnd.append(p*p+(1-p)**2)
      for j in r['adj']:
        if j>i and j not in r['eq']:a[W[i]+W[j]]+=1
      if r['nested']:ne[(W[r['parent']],W[i])]+=1
  print('\n',s,'equal-shaped faces treated alike',e[1],'/',sum(e),'= %.2f'%(e[1]/sum(e)),'| unequal wall neighbours none/one/both',a[0],a[1],a[2],'| (container,nested)',dict(ne),'| washed share quartiles',np.round(np.quantile(sh,[.1,.25,.5,.75,.9]),2))
# groups of equal faces, then choose
def groups(R):
  seen=set();G=[]
  for i in range(len(R)):
    if i in seen:continue
    st=[i];g=[]
    while st:
      k=st.pop()
      if k in seen:continue
      seen.add(k);g.append(k);st+=R[k]['eq']
    G.append(g)
  return G
def base(R):return [i for i,r in enumerate(R)]
def rule(R,mode):
  n=len(R);W=[0]*n;G=groups(R)
  # one decision per separate object: nested parts are marks on the object that holds them
  for si in {tuple(sorted([i]+[j for j in range(n) if j!=i and reach(R,i,j)])) for i in range(n)}:
    if R[si[0]]['nested'] and mode!='nonest':continue
    H=[h for h in ([k for k in g if k in si] for g in G) if h];ar=lambda g:sum(R[k]['a'] for k in g);T=sum(map(ar,H))
    if len(H)==1:pick=H
    else:
      if mode in('big','nonest'):pick=[max(H,key=ar)]
      if mode=='small':pick=[min(H,key=ar)]
      if mode=='second':
        q=sorted(H,key=ar);pick=[max([g for g in q[:-1]],key=ar)]
      if mode=='balance':pick=[min(H,key=lambda g:abs(ar(g)/T-.4))]
      if mode=='top':pick=[min(H,key=lambda g:min(R[k]['cy'] for k in g))]
      if mode=='colour':
        pick=[];
        for g in sorted(H,key=ar,reverse=True):
          if not any(j in q for q in pick for k in g for j in R[k]['adj']):pick.append(g)
    for g in pick:
      for k in g:W[k]=1
  return W
def reach(R,i,j):
  seen={i};st=[i]
  while st:
    for q in R[st.pop()]['adj']:
      if q not in seen:seen.add(q);st.append(q)
  return j in seen
for s in D:
  ic=multi(s);print(s,{m:round(np.mean([rule(x['rows'],m)==x['wash'] for x in ic.values()]),3) for m in['big','small','second','balance','top','colour','nonest']})
  # how many choices remain once equal faces are tied together, and is one of three simple picks right
  print('  any of big/small/colour/all right:',round(np.mean([x['wash'] in [rule(x['rows'],m) for m in['big','small','colour','second']]+[[1]*x['n']] for x in ic.values()]),3))
  split=[x for x in ic.values() if any(r['adj'] for r in x['rows'])];un=[x for x in ic.values() if not any(r['adj'] for r in x['rows'])]
  print('  no shared walls:',len(un),'rule big',round(np.mean([rule(x['rows'],'big')==x['wash'] for x in un]),3),'| shared walls:',len(split),round(np.mean([rule(x['rows'],'big')==x['wash'] for x in split]),3))
