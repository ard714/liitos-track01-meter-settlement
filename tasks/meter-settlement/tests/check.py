"""Trusted host driver. Candidate containers receive no grader files."""
import argparse
import contextlib
from contextlib import ExitStack
import http.server
import json
import os
from pathlib import Path
import shutil
import socketserver
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import uuid

TASK = Path(__file__).resolve().parents[1]
ENV = TASK / 'environment'
DAY = '1970-01-01'


def require(condition, why):
    if not condition:
        raise AssertionError(why)


def feed(key, total, revision=0):
    return dict(id=key, readings=[['X',0,0,0],['X',10,revision,total]],
                resets=[], bands=[[0,'flat']], offsets=[[0,0]])


def amount(n):
    return [['X',DAY,'flat',n]]


one = feed('z1',10)
two = feed('a2',7,1)
first = [('z1',amount(10))]
both = first + [('a2',amount(-3))]


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_PUT(self):
        g = self.server
        key = self.path.removeprefix('/settlements/')
        size = int(self.headers.get('Content-Length', '-1'))
        if not 0 <= size <= 1048576:  # All fixture bodies are under 1 KiB.
            self.send_error(413)
            return
        self.connection.settimeout(6)
        data = json.loads(self.rfile.read(size))
        with g.guard:
            g.calls.append((key,data))
            mode = g.mode
            if mode == 'hold':
                g.held_keys.append(key)
            if not self.path.startswith('/settlements/'):
                status = 404
            elif mode == 'down':
                status = 503
            elif mode == 'unacknowledged':
                status = 204
            elif mode == 'conflict':
                status = 409
            elif key in g.paid:
                status = 200 if g.paid[key] == data else 409
            else:
                g.paid[key] = data
                status = 200
            g.entered.set()
        if mode == 'hold':
            g.release.wait(12)
        if mode == 'drop':
            return
        try:
            self.send_response(status)
            self.send_header('Content-Length','0')
            self.end_headers()
        except OSError:
            pass


class Case:
    def __init__(self, root, src, docker):
        self.root, self.docker = root, docker
        self.state = root/'state'
        self.state.mkdir()
        self.db = self.state/'ledger.db'
        self.processes = []
        self.schema = None
        self.sql((ENV/'schema.sql').read_text())
        self.src = root/'close.py'
        shutil.copyfile(src,self.src)
        if docker:
            self.endpoint = '/service/gw.sock'
            folder = root/'service'
            folder.mkdir()
            self.g = socketserver.ThreadingUnixStreamServer(str(folder/'gw.sock'), Handler)
        else:
            for f in ['meter.py','ledger.py','gateway.py']:
                shutil.copyfile(ENV/f, root/f)
            self.g = socketserver.ThreadingTCPServer(('127.0.0.1',0),Handler)
            self.endpoint = 'tcp:'+str(self.g.server_address[1])
        g = self.g
        g.daemon_threads = True
        g.held_keys = []
        g.paid, g.calls, g.mode = {}, [], 'ok'
        g.entered, g.release, g.guard = threading.Event(), threading.Event(), threading.Lock()
        threading.Thread(target=g.serve_forever,args=(0.02,),daemon=True).start()

    def sql(self, query):
        for suffix in ('','-wal','-shm','-journal'):
            require(not Path(str(self.db)+suffix).is_symlink(),'linked ledger file')
        if self.schema is not None:
            require(self.db.is_file(),'missing ledger')
        with contextlib.closing(sqlite3.connect(self.db,timeout=.1)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            if self.schema is not None:
                actual = db.execute('SELECT type,name,sql FROM sqlite_schema ORDER BY type,name').fetchall()
                require(actual == self.schema,'schema or trigger changed')
            with db:
                if query.startswith('SELECT'):
                    return db.execute(query).fetchall()
                db.executescript(query)
                self.schema = db.execute('SELECT type,name,sql FROM sqlite_schema ORDER BY type,name').fetchall()

    def start(self, update=None):
        name = 'settle-'+uuid.uuid4().hex
        folder = Path('/state') if self.docker else self.state
        args = ['apply' if update else 'deliver', str(folder/'ledger.db'), self.endpoint]
        if update:
            filename = name+'.json'
            (self.state/filename).write_text(json.dumps(update))
            args.append(str(folder/filename))
        if self.docker:
            cmd = ['docker','run','--rm','--name',name,'--network=none','--cpus=1',
                   '--memory=512m','--pids-limit=64','--cap-drop=ALL','--security-opt=no-new-privileges','--read-only',
                   '--user',f'{os.getuid()}:{os.getgid()}','--tmpfs','/tmp:size=64m',
                   '-v',str(self.src)+':/work/close.py:ro',
                   '-v',str(self.state)+':/state',
                   '-v',str(self.root/'service')+':/service:ro',
                   'meter-settlement:qc','sh','-c',
                   'echo ready; python close.py "$@" >/dev/null; code=$?; '
                   'case "$code" in 125|126|127) exit 1;; *) exit "$code";; esac',
                   'worker',*args]
        else:
            cmd = [sys.executable,'close.py',*args]
        p = subprocess.Popen(cmd,cwd=self.root,stdout=subprocess.PIPE if self.docker else subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        p.tag = name
        self.processes.append(p)
        if self.docker:
            # Exclude image/container startup from the worker budget.
            import selectors
            with selectors.DefaultSelector() as selector:
                selector.register(p.stdout,selectors.EVENT_READ)
                if not selector.select(timeout=10) or p.stdout.readline().strip()!=b'ready':
                    raise RuntimeError('container did not reach worker entry point')
            p.stdout.close()
        p.deadline = time.monotonic()+12
        return p

    def stop(self,p,*,cleanup=False):
        if p.poll() is None:
            if self.docker:
                # The docker run client can outlive its --rm container.
                result = subprocess.run(['docker','kill',p.tag],capture_output=True,timeout=10)
                if result.returncode:
                    if not cleanup:
                        result.check_returncode()
                    code = p.wait(timeout=10)
                    remaining = subprocess.run(
                        ['docker','ps','-aq','--filter','name=^/'+p.tag+'$'],
                        check=True,capture_output=True,timeout=10)
                    if remaining.stdout.strip() or code in (125,126,127):
                        result.check_returncode()
                    return
            else:
                p.kill()
            p.wait(timeout=10)

    def finish(self,p,ok=True):
        code = p.wait(timeout=max(0,p.deadline-time.monotonic()))
        if self.docker and code in (125,126,127):
            raise RuntimeError('container launch failed')
        require((code==0)==ok, f'unexpected exit {code}')

    def run(self,update=None,ok=True):
        self.finish(self.start(update),ok)

    def effects(self,expected):
        require(list(self.g.paid.items())==expected, f'effects {list(self.g.paid.items())!r}, expected {expected!r}')
        require(self.sql('SELECT id,confirmed FROM settlements JOIN batches USING(seq) ORDER BY seq') ==
                [(k,1) for k,_ in expected], 'confirmation mismatch')

    def cleanup(self):
        self.g.release.set()
        with ExitStack() as stack:
            stack.callback(self.g.server_close)
            stack.callback(self.g.shutdown)
            for p in self.processes:
                stack.callback(self.stop,p,cleanup=True)


def rollback(c):
    c.sql("CREATE TRIGGER refuse BEFORE INSERT ON settlements BEGIN SELECT RAISE(ABORT,'busy'); END;")
    c.run(one,False)
    require(not c.g.calls,'external request on failed post')
    for table in ['batches','bills','adjustments','settlements']:
        require(not c.sql('SELECT * FROM '+table),'partial mutation '+table)
    c.sql('DROP TRIGGER refuse;')
    c.run(one)
    c.effects(first)


def crash(c):
    c.g.mode = 'hold'
    p = c.start(one)
    require(c.g.entered.wait(5),'no request at barrier')
    try:
        require(c.sql('SELECT id FROM batches')==[('z1',)],'not committed before request')
        require(c.sql('SELECT confirmed FROM settlements')==[(0,)],'confirmed before reply')
        c.stop(p)
    finally:
        c.g.release.set()
    c.g.mode = 'ok'
    c.run()
    c.effects(first)
    require(c.g.calls.count(first[0])>=2,'no recovery after uncertain response')


def frozen(c):
    c.g.mode = 'down'
    c.run(one)
    c.run(two)
    require(c.g.calls and all(k=='z1' for k,_ in c.g.calls),'attempted later receipt while head unavailable')
    require(c.sql('SELECT wh FROM bills')==[(7,)],'correction missing')
    require(c.sql('SELECT confirmed FROM settlements ORDER BY seq')==[(0,),(0,)],'pending rows missing')
    c.g.mode = 'ok'
    c.run()
    c.effects(both)


def slow(c):
    c.g.mode = 'hold'
    p = c.start(one)
    require(c.g.entered.wait(5),'first request missing')
    q = c.start(two)
    end = q.deadline-9
    try:
        while time.monotonic()<end:
            try:
                if c.sql('SELECT id FROM batches ORDER BY seq')==[('z1',),('a2',)]:
                    break
            except sqlite3.OperationalError:
                pass
            time.sleep(.02)
        else:
            raise AssertionError('second receipt blocked by paused reply')
        require('a2' not in c.g.paid,'advanced before first acknowledgement')
    finally:
        with c.g.guard:
            c.g.mode = 'ok'
            c.g.release.set()
    c.finish(p)
    c.finish(q)
    require('a2' not in c.g.held_keys,'request during earlier pause')
    c.run()
    c.effects(both)


def ordering(c):
    c.g.mode = 'down'
    c.run(one)
    c.g.mode = 'ok'
    c.run(two)
    c.effects(both)


def replay(c):
    c.g.mode = 'drop'
    c.run(one)
    require(c.sql('SELECT confirmed FROM settlements')==[(0,)],'lost reply marked confirmed')
    c.g.mode = 'ok'
    c.run(dict(reversed(list(one.items()))))
    c.effects(first)
    c.run(two)
    c.run(one)
    before = list(c.g.calls)
    c.run(feed('z1',99),False)
    c.run(dict(one,readings=one['readings'][::-1]),False)
    require(c.g.calls==before,'request during rejected receipt reuse')
    c.run(feed('noop',7,1))
    c.effects(both)
    require(c.sql('SELECT id FROM batches ORDER BY seq')==[('z1',),('a2',),('noop',)],'idempotency')
    require(c.sql('SELECT id,delta FROM adjustments ORDER BY id')==[('a2',-3),('z1',10)],'bad history')
    require(all(k!='noop' for k,_ in c.g.calls),'zero change sent')


def conflict(c):
    c.g.mode = 'unacknowledged'
    c.run(one)
    require(c.g.calls and c.sql('SELECT confirmed FROM settlements')==[(0,)],'204 incorrectly acknowledged')
    c.g.mode = 'conflict'
    c.run(one)
    before = len(c.g.calls)
    c.run(None,False)
    require(len(c.g.calls)>before,'deliver did not retry pending head')
    require(c.sql('SELECT confirmed FROM settlements')==[(0,)],'409 lost pending work')
    c.g.mode = 'ok'
    c.run()
    c.effects(first)


def invalid(c):
    c.run(dict(one,readings=[['X',0,0,10],['X',10,0,1]]),False)
    require(not c.g.calls and not c.sql('SELECT * FROM batches'),'invalid batch published')
    if c.docker:
        endpoint = c.endpoint
        c.endpoint = '/service/missing.sock'
        try:
            c.run(one)
            require(c.sql('SELECT confirmed FROM settlements')==[(0,)],'missing socket lost posting')
        finally:
            c.endpoint = endpoint
    c.run(one)
    c.effects(first)


def tariffs(c):
    rows = [['Y',0,0,0],['Y',4,0,1],['X',0,0,0],['X',4,0,1]]
    update = dict(one,readings=rows,bands=[[0,'z'],[2,'a']],controls=[[DAY,'a',1]])
    c.run(update)
    body = [['X',DAY,'a',1],['Y',DAY,'z',1]]
    c.effects([('z1',body)])
    require(c.sql('SELECT * FROM bills ORDER BY meter')==list(map(tuple,body)),'meter regression')


def grade(src,docker):
    failures = 0
    for test in [rollback,crash,frozen,slow,ordering,replay,conflict,invalid,tariffs]:
        with tempfile.TemporaryDirectory() as tmp:
            c = Case(Path(tmp),src,docker)
            try:
                test(c)
                print(test.__name__,'PASS',flush=True)
            except (AssertionError,sqlite3.Error,subprocess.TimeoutExpired) as exc:
                print(test.__name__,'FAIL',type(exc).__name__,str(exc) if isinstance(exc,AssertionError) else '',flush=True)
                failures += 1
            finally:
                c.cleanup()
    print('reward',int(not failures),flush=True)
    return int(bool(failures))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('candidate',type=Path)
    parser.add_argument('--local',action='store_true')
    opts = parser.parse_args()
    sys.exit(grade(opts.candidate,not opts.local))
