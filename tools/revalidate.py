"""Run the matrix and then regrade the frozen independent submission."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from audit_qc import audit

root = Path(__file__).resolve().parents[1]
task = root/'tasks/meter-settlement'
candidate = root/'experiments/reviews/unscored-mur4s7kx/close.py'
with subprocess.Popen([sys.executable,str(root/'tools/replay.py')],stdout=subprocess.PIPE,text=True) as proc:
    first = proc.stdout.readline().strip()
    print(first,flush=True)
    for line in proc.stdout:
        print(line,end='',flush=True)
    if proc.wait() or not first:
        raise SystemExit('QC incomplete. Inspect stdout and stderr in the run directory.')
folder = Path(first)
report = audit(folder)
(folder/'audit.json').write_text(json.dumps(report,indent=2))
if not candidate.is_file() or candidate.is_symlink():
    raise SystemExit('Missing regular alternative file')
print('Checking the independent alternative in fresh workers',flush=True)
with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
    data = candidate.read_bytes()
    if hashlib.sha256(data).hexdigest() != '18a1f38d933e329aefc1da49c24a659bc8e4f51a8bc4576a8210ed4e468c1345':
        raise SystemExit('Alternative submission changed')
    src = Path(tmp)/'close.py'
    src.write_bytes(data)
    grade = subprocess.run(['sh','tests/test.sh',str(src)],cwd=task,capture_output=True,text=True,
                           env=dict(os.environ,TMPDIR='/tmp',REWARD_DIR=tmp))
    (folder/'alternative.log').write_text(grade.stdout)
    reward = (Path(tmp)/'reward.txt').read_text().strip()
    print(grade.stdout,flush=True)
    if grade.returncode or reward!='1' or grade.stdout.count(' PASS\n')!=9 or not grade.stdout.endswith('reward 1\n'):
        raise SystemExit('Alternative requires investigation')
if subprocess.check_output(['docker','ps','-aq','--filter','name=^/settle-']).strip():
    raise SystemExit('Check remaining containers')
(folder/'alternative.reward').write_text('1\n')
print('Matrix and alternative passed. No model calls made.')
