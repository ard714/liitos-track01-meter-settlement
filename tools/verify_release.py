"""Check packaged artifacts and evidence offline, without executing a submission."""
from pathlib import Path
import hashlib
import json
import sys
from audit_qc import audit, checks
from results import summarize

root=Path(__file__).resolve().parents[1]
reports=root/'experiments/reports'
trials=root/'experiments/solver-runs'
task=root/'tasks/meter-settlement'

def verify(value,message):
    if not value:
        raise SystemExit(message)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def verify_grade(folder,expected,file='checks.log'):
    lines=(folder/file).read_text().splitlines()
    verify(len(lines)==len(checks)+1 and lines[-1]=='reward '+str(expected),'incomplete grade '+folder.name)
    verify(all(l==name+' PASS' or l.startswith(name+' FAIL ') for l,name in zip(lines,checks)),'check list differs')
    verify(all(l.endswith(' PASS') for l in lines[:-1])==bool(expected),'reward mismatch')

if __name__=='__main__':
    manifest=root/'experiments/manifests/current.sha256'
    for row in manifest.read_text().splitlines():
        h,path=row.split('  ',1)
        verify(sha(root/path)==h,'source mismatch '+path)
    qc=root/'experiments/docker-qc'/(reports/'run-id.txt').read_text().strip()
    result=audit(qc)
    verify(result==json.loads((qc/'audit.json').read_text()),'QC audit mismatch')
    print('QC:',len(result['results']),'complete trials,',result['checks'],'scenario outcomes')
    reviews=root/'experiments/reviews'
    for role in ['fairness','alternative','robustness']:
        data=json.loads((reviews/role/'meta.json').read_text())
        verify(not data['scored'] and data['image']==result['image'] and data['observed']==data['model_requested'],role+' metadata')
    alt=reviews/'alternative'
    verify((alt/'reward.txt').read_text().strip()=='1','alternative reward missing')
    verify_grade(alt,1,'grade.log')
    seen=set()
    for f in trials.glob('trial-*/run.json'):
        trial=json.loads(f.read_text())
        verify(trial['version']=='V4' and trial['id']==f.parent.name,'run identity')
        verify(trial['manifest_sha256']==sha(manifest) and trial['image']==result['image'],'run version mismatch')
        verify(trial['instruction_sha256']==sha(task/'instruction.md'),'public request mismatch')
        verify(trial['classification'] in ('valid','invalid'),'unclassified')
        verify(sha(f.with_name('close.py'))==trial['submission_sha256'],'submission mismatch')
        if trial['reward'] is not None:
            verify_grade(f.parent,trial['reward'])
        if trial['classification']=='valid':
            verify(trial['reward'] in (0,1),'missing grade')
            verify(trial['model_observed']==trial['model_requested'],'model mismatch')
            events=[json.loads(l) for l in f.with_name('transcript.jsonl').read_text().splitlines()]
            verify(any(e.get('init',{}).get('model')==trial['model_observed'] for e in events),'missing model evidence')
        seen.add(trial['id'])
    verify(len(seen)==5,'incomplete launch ledger')
    verify(list(summarize(trials))==json.loads((reports/'results.json').read_text()),'incorrect model summaries')
    print('Three independent review records and',len(seen),'solver launch records checked')
