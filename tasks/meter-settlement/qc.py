"""Reproduce the frozen grader matrix. Run from the task directory."""
import argparse
import tempfile
import time
import json
from datetime import datetime, timezone
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

parser = argparse.ArgumentParser()
parser.add_argument('--local',action='store_true')
opts = parser.parse_args()
logs = Path('evidence')/('local' if opts.local else 'docker')
logs.mkdir(parents=True,exist_ok=True)
logs = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-'),dir=logs))
print('QC evidence',logs,flush=True)
if not opts.local:
    subprocess.run(['docker','build','-t','meter-settlement:v4','environment'],check=True)
jobs = [('starter'+str(i),'environment/close.py',0,'frozen') for i in [1,2]]
jobs += [('reference%02d'%i,'solution/close.py',1,None) for i in range(1,21)]
jobs += [(k,'controls/'+k+'.py',0,why) for k,why in zip('ABCDEFGHI',['rollback','crash','frozen','slow','ordering','attribution','residual','residual','cutover'])]


def check(job):
    label,src,want,reason = job
    cmd = [sys.executable,'-I','tests/check.py',src]
    if opts.local:
        cmd.append('--local')
    started = datetime.now(timezone.utc).isoformat()
    start = time.monotonic()
    run = subprocess.run(cmd,capture_output=True,text=True,timeout=210)
    (logs/(label+'.log')).write_text(run.stdout+run.stderr,encoding='utf8')
    (logs/(label+'.json')).write_text(json.dumps(dict(
        id=label, started=started, seconds=time.monotonic()-start,
        candidate=src, exit=run.returncode, expected=want),indent=2))
    lines = run.stdout.splitlines()
    checks = ['rollback','crash','frozen','slow','ordering','replay','conflict','invalid','tariffs','attribution','residual','cutover','recovery','contention']
    complete = len(lines)==len(checks)+1 and all(line.startswith((name+' PASS', name+' FAIL '))
                                      for name,line in zip(checks,lines))
    ok = (complete and run.returncode==1-want and run.stdout.strip().endswith('reward '+str(want))
          and (reason is None or (reason+' FAIL') in run.stdout))
    print(label, 'expected result' if ok else 'REVIEW',flush=True)
    return ok


with ThreadPoolExecutor(3 if opts.local else 1) as pool:
    results = list(pool.map(check,jobs))
sys.exit(int(not all(results)))
