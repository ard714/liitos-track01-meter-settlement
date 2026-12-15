"""Trusted V4 implementation."""
import contextlib
import fcntl
import json
from pathlib import Path
import sqlite3
import sys
import time
from gateway import put
from ledger import post


def repair(db):
    imported = db.execute('SELECT through_seq FROM imports WHERE reconciled=0').fetchone()
    if imported is None:
        return
    with contextlib.closing(sqlite3.connect(':memory:')) as replay:
        replay.executescript(Path(__file__).with_name('schema.sql').read_text())
        for seq, key, raw in db.execute('SELECT seq,id,payload FROM batches WHERE seq<=? ORDER BY seq', imported):
            post(replay, json.loads(raw))
            actual = adjustments(db, key)
            correct = adjustments(replay, key)
            diff = [(seq, *cell, correct.get(cell, 0) - actual.get(cell, 0))
                    for cell in correct.keys() | actual.keys()
                    if correct.get(cell, 0) != actual.get(cell, 0)]
            if diff:
                db.executemany('INSERT INTO repairs VALUES(?,?,?,?,?)', diff)
                db.execute('INSERT INTO repair_queue(seq) VALUES(?)', (seq,))
        if sorted(db.execute('SELECT * FROM bills')) == sorted(replay.execute('SELECT * FROM bills')):
            db.execute('DELETE FROM repairs')
            db.execute('DELETE FROM repair_queue')
        db.execute('DELETE FROM bills')
        db.executemany('INSERT INTO bills VALUES(?,?,?,?)', replay.execute('SELECT * FROM bills'))
    db.execute('UPDATE imports SET reconciled=1')


def adjustments(db, key):
    return {(m,d,b):n for m,d,b,n in db.execute(
        'SELECT meter,day,band,delta FROM adjustments WHERE id=?', (key,))}


def head(db):
    return db.execute("""
        SELECT seq,id,0 AS is_repair,
               CASE WHEN seq<=COALESCE((SELECT through_seq FROM imports),0) THEN 0 ELSE 2 END AS phase
        FROM settlements JOIN batches USING(seq) WHERE confirmed=0
        UNION ALL
        SELECT seq,id,1,1 FROM repair_queue JOIN batches USING(seq) WHERE confirmed=0
        ORDER BY phase,seq LIMIT 1
    """).fetchone()


def drain(db, path, endpoint, deadline):
    with open(path+'.lock','ab') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while item := head(db):
            seq,key,is_repair,_ = item
            if is_repair:
                body = list(db.execute('SELECT meter,day,band,delta FROM repairs WHERE seq=? ORDER BY 1,2,3',(seq,)))
                key = 'fix:'+key
                table = 'repair_queue'
            else:
                body = [(*cell,n) for cell,n in sorted(adjustments(db,key).items())]
                table = 'settlements'
            if time.monotonic() >= deadline:
                return False
            try:
                status = put(endpoint,key,body)
            except Exception:
                return False
            if status != 200:
                return False
            with db:
                db.execute(f'UPDATE {table} SET confirmed=1 WHERE seq=?',(seq,))
        return True


def main(operation, path, endpoint, *files):
    deadline = time.monotonic()+11
    with contextlib.closing(sqlite3.connect(path,timeout=3)) as db:
        with db:
            db.execute('BEGIN IMMEDIATE')
            repair(db)
            if operation=='apply':
                update = json.loads(Path(files[0]).read_text(encoding='utf-8'))
                key = update['id']
                if post(db,update) and adjustments(db,key):
                    db.execute('INSERT INTO settlements(seq) SELECT seq FROM batches WHERE id=?',(key,))
        try:
            done = drain(db,path,endpoint,deadline)
        except (sqlite3.Error,OSError):
            done = False
        return 0 if operation=='apply' or done else 1


if __name__=='__main__':
    sys.exit(main(*sys.argv[1:]))
