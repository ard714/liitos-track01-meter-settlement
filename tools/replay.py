"""Run trusted QC from a fresh Linux copy and preserve its evidence."""
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
task = Path('tasks/meter-settlement')
def now():
    return datetime.datetime.now(datetime.timezone.utc)
def hashes(base):
    return {str(f.relative_to(base)):hashlib.sha256(f.read_bytes()).hexdigest()
            for f in sorted((base/task).rglob('*')) if f.is_file()
            and not {'evidence','__pycache__'}.intersection(f.parts)}

out = Path(tempfile.mkdtemp(prefix=now().strftime('%Y%m%dT%H%M%SZ-'),
                            dir=root/'experiments/docker-qc'))
print(out,flush=True)
with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
    base = Path(tmp)
    shutil.copy2(root/'linux-qc.sh',base)
    shutil.copytree(root/task,base/task,ignore=shutil.ignore_patterns('evidence','__pycache__'))
    manifest = hashes(root)
    if manifest != hashes(base):
        raise SystemExit('Working copy mismatch')
    (out/'task.json').write_text(json.dumps(manifest,indent=2))
    start = time.monotonic()
    meta = dict(run_id=out.name,version='V3.1',start=now().isoformat(),
                command=['sh','linux-qc.sh'])
    with (out/'stdout').open('wb') as stdout, (out/'stderr').open('wb') as stderr:
        with subprocess.Popen(meta['command'],cwd=base,stdout=subprocess.PIPE,stderr=stderr) as result:
            for line in result.stdout:
                stdout.write(line)
                stdout.flush()
                if b'expected result' in line or b'REVIEW' in line or b'Docker checks' in line:
                    print(line.decode().strip(),flush=True)
            result.wait()
    meta.update(end=now().isoformat(),seconds=time.monotonic()-start,exit=result.returncode)
    (out/'run.json').write_text(json.dumps(meta,indent=2))
    if (base/task/'evidence').exists():
        shutil.copytree(base/task/'evidence',out/'evidence')
    if result.returncode == 0:
        for name,cmd in [
            ('image',['docker','image','inspect','--format','{{.Id}}','meter-settlement:qc']),
            ('remaining',['docker','ps','-aq','--filter','name=^/settle-'])]:
            data = subprocess.check_output(cmd)
            (out/name).write_bytes(data)
            if name=='remaining' and data.strip():
                raise SystemExit('Check remaining settlement containers')
    raise SystemExit(result.returncode)
