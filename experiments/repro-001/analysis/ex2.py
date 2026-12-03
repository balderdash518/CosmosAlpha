import json,glob,os,re
ROOT='C:/Users/Administrator/cosmosalpha-runs'
def load(run,t):
    return [json.load(open(f,encoding='utf-8')) for f in glob.glob(os.path.join(ROOT,run,'objects',t,'*.json'))]
NEGINT=re.compile(r'(?<![\w.])-\d+(?![\d.eE])')
def strip_sign(e):
    e=e.replace(' ','')
    for pat in [r'^sub\(0,(.*)\)$', r'^mul\((.*),-1(?:\.0)?\)$', r'^mul\(-1(?:\.0)?,(.*)\)$']:
        m=re.match(pat,e)
        if m: return m.group(1),True
    return e,False
for u in ['csi300','csi500','csi1000']:
    run=f'graph-{u}-001'
    ex=[p['proposed_expression'] for p in load(run,'factor_proposal')]
    neg=[e for e in ex if NEGINT.search(e)]
    winneg=[e for e in neg if re.search(r'(ts_\w+|decay_linear|delay|delta|corr|cov)\([^()]*,\s*-\d+\)',e)]
    snaps=sorted(glob.glob(os.path.join(ROOT,run,'objects','graph_snapshot','*.json')),key=os.path.getmtime)
    s=json.load(open(snaps[-1],encoding='utf-8'))
    nodes=s['graph']['nodes'] if 'graph' in s else s['nodes']
    if isinstance(nodes,dict): nodes=list(nodes.values())
    exprs={n['expression'].replace(' ','') for n in nodes}
    flips=[]
    for n in nodes:
        b,f=strip_sign(n['expression'])
        if f and b in exprs: flips.append(n['expression'])
    print(u,'proposals',len(ex),'with negative int literal',len(neg),'of which in window position',len(winneg),'| nodes',len(nodes),'exact sign-flip twins',len(flips))
    for e in flips[:2]: print('   FLIP:',e)
