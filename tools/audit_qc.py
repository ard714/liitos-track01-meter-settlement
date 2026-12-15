"""Audit a saved WSL replay against current sources, independently of qc.py."""
import hashlib
import json
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
checks = 'rollback crash frozen slow ordering replay conflict invalid tariffs attribution residual cutover recovery contention'.split()


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def audit(folder):
    run = json.loads((folder/'run.json').read_text())
    require(run['exit']==0 and run['run_id']==folder.name,'Incomplete run')
    require((folder/'remaining').read_bytes()==b'', 'Unresolved container inventory')
    image = (folder/'image').read_text().strip()
    require(re.fullmatch(r'sha256:[a-f0-9]{64}',image) and image in (folder/'stderr').read_text(),
            'Image identity mismatch')
    task = root/'tasks/meter-settlement'
    sources = {str(f.relative_to(root)):hashlib.sha256(f.read_bytes()).hexdigest()
               for f in task.rglob('*') if f.is_file() and not {'evidence','__pycache__'}.intersection(f.parts)}
    require(sources==json.loads((folder/'task.json').read_text()),'Source mismatch')
    expected = {f'starter{i}':('environment/close.py','frozen') for i in (1,2)}
    expected.update({f'reference{i:02}':('solution/close.py',None) for i in range(1,21)})
    expected.update({k:(f'controls/{k}.py',target) for k,target in zip('ABCDEFGHI',checks[:5]+['attribution','residual','residual','cutover'])})
    logs = list((folder/'evidence/docker').glob('*/*.log'))
    require(len(logs)==31 and {f.stem for f in logs}==set(expected),'Unexpected trial set')
    results = {}
    for f in sorted(logs):
        name = f.stem
        candidate,target = expected[name]
        reward = int(target is None)
        meta = json.loads(f.with_suffix('.json').read_text())
        require((meta['id'],meta['candidate'],meta['exit'],meta['expected'])==
                (name,candidate,1-reward,reward),f'{name} metadata mismatch')
        lines = f.read_text().splitlines()
        require(len(lines)==len(checks)+1 and lines[-1]==f'reward {reward}',f'{name} invalid reward')
        failed = []
        for label,line in zip(checks,lines):
            if line.startswith(label+' FAIL '):
                failed.append(label)
            else:
                require(line==label+' PASS',f'{name} malformed {label}')
        require(not failed if reward else target in failed,f'{name} wrong outcome')
        results[name]=dict(reward=reward,failed=failed,seconds=meta['seconds'])
    return dict(run_id=folder.name,image=image,scored=False,checks=len(logs)*len(checks),results=results)


if __name__=='__main__':
    print(json.dumps(audit(Path(sys.argv[1])),indent=2))
