import json,glob,os,re,sys
import sys
ROOT='C:/Users/Administrator/cosmosalpha-runs'
def load(run,t):
    out=[]
    for f in glob.glob(os.path.join(ROOT,run,'objects',t,'*.json')):
        out.append(json.load(open(f,encoding='utf-8')))
    return out
def dep(e):
    d=m=0
    for c in e:
        if c=='(':d+=1;m=max(m,d)
        elif c==')':d-=1
    return m
for u in ['csi300','csi500','csi1000']:
    run=f'graph-{u}-001'
    props=load(run,'factor_proposal')
    s=json.dumps(props[0])[:0]
    exprs=[]
    for p in props:
        b=p.get('payload',p)
        e=b.get('proposed_expression') or (b.get('body') or {}).get('proposed_expression')
        if e: exprs.append(e)
    neg=[e for e in exprs if re.search(r',\s*-\d+\)',e)]
    deep=sorted([(dep(e),e) for e in exprs if dep(e)>8],reverse=True)
    print('==',u,'proposals',len(exprs),'neg-window',len(neg),'depth>8',len(deep), 'depth 9..15',sum(1 for d,_ in deep if d<=15))
    for e in neg[:2]: print('  NEG:',e[:220])
    for d,e in deep[-2:]: print('  DEPTH',d,':',e[:260])
