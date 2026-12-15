import json
import os
import sqlite3
import sys
from contextlib import closing, contextmanager
from ledger import post
from gateway import put


@contextmanager
def exclusive(name):
    with open(name, 'a+b') as handle:
        try:
            if os.name == 'nt':
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def changes(db, key):
    return list(db.execute('SELECT meter,day,band,delta FROM adjustments WHERE id=? ORDER BY 1,2,3',(key,)))


def deliver(db, path, endpoint):
    with exclusive(path+'.lock') as acquired:
        if not acquired:
            return False
        while True:
            item = db.execute('SELECT seq,id FROM settlements JOIN batches USING(seq) '
                              'WHERE confirmed=0 ORDER BY seq ASC LIMIT 1').fetchone()
            if item is None:
                return True
            seq, key = item
            body = changes(db, key)
            try:
                with db:
                    db.execute('UPDATE settlements SET confirmed=1 WHERE seq=?',(seq,))
                status = put(endpoint, key, body)
            except Exception:
                return False
            if status != 200:
                return False
            with db:
                db.execute('UPDATE settlements SET confirmed=1 WHERE seq=?',(seq,))


def main(args):
    operation, path, endpoint, *files = args
    with closing(sqlite3.connect(path, timeout=3)) as db:
        if operation == 'apply':
            with open(files[0],encoding='utf8') as stream:
                update = json.load(stream)
            with db:
                db.execute('BEGIN IMMEDIATE')
                new = post(db, update)
                key = update['id']
                if new and changes(db,key):
                    db.execute('INSERT INTO settlements(seq) SELECT seq FROM batches WHERE id=?',(key,))
        try:
            done = deliver(db, path, endpoint)
        except (OSError, sqlite3.Error):
            done = False
        return 0 if operation == 'apply' or done else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
