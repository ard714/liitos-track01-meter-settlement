"""Derive model-specific results from adjudicated runs without pooling versions."""
from collections import defaultdict
from math import comb, sqrt
from pathlib import Path
import json

def rates(n,c):
    if not 0 <= c <= n:
        raise ValueError('invalid totals')
    if not n:
        return {}
    z=1.959963984540054
    p=c/n
    den=1+z*z/n
    mid=(p+z*z/(2*n))/den
    half=z*sqrt(p*(1-p)/n+z*z/(4*n*n))/den
    stats={'pass@1':p,'wilson95':[max(0.,mid-half),min(1.,mid+half)]}
    if n>=3:
        stats['pass@3']=1-comb(n-c,3)/comb(n,3)
    return stats

def summarize(folder):
    groups=defaultdict(list)
    for f in sorted(folder.glob('trial-*/run.json')):
        m=json.loads(f.read_text())
        key=(m['version'],m['manifest_sha256'],m['model_requested'],m['harness'])
        groups[key].append(m)
    for (version,sha,model,harness),runs in groups.items():
        valid=[m for m in runs if m['classification']=='valid']
        c=sum(m['reward'] for m in valid)
        yield dict(version=version,manifest=sha,model_requested=model,harness=harness,
                   n=len(valid),c=c,invalid=sum(m['classification']=='invalid' for m in runs),
                   pending=sum(m['classification']=='pending' for m in runs),
                   **rates(len(valid),c))

if __name__=='__main__':
    print(json.dumps(list(summarize(Path(__file__).resolve().parents[1]/'experiments/solver-runs')),indent=2))
