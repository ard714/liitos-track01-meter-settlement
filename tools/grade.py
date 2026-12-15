"""Run the host verifier against one regular file in clean Docker workers."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parents[1]
task=root/'tasks/meter-settlement'
if len(sys.argv)!=2:
    raise SystemExit('usage: python3 tools/grade.py PATH_TO_CLOSE_PY')
source=Path(sys.argv[1])
if source.is_symlink() or not source.is_file():
    raise SystemExit('regular submission file required')
with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
    submitted=Path(tmp)/'close.py'
    shutil.copyfile(source,submitted)
    run=subprocess.run(['sh','tests/test.sh',str(submitted)],cwd=task,env=dict(os.environ,TMPDIR='/tmp',REWARD_DIR=tmp),
                       stdout=subprocess.PIPE,text=True)
    print(run.stdout,end='')
    reward=(Path(tmp)/'reward.txt').read_text().strip()
    if len(run.stdout.splitlines())!=15 or not run.stdout.endswith('reward '+reward+'\n') or run.returncode!=1-int(reward):
        raise SystemExit('Incomplete grade. Investigate infrastructure.')
    sys.exit(run.returncode)
