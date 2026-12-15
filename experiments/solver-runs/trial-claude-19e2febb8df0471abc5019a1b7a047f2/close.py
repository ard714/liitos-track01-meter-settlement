"""Billing settlement worker.

    python close.py apply DB SOCKET UPDATE
    python close.py deliver DB SOCKET

Posting and settlement bookkeeping happen in one SQLite transaction.
Delivery is a separate outbox drain guarded by a sibling lock file, so a
slow settlement service never blocks another process from posting.
"""
import http.client
import json
import os
import socket
import sqlite3
import sys
import time

START = time.monotonic()
BUDGET = 11.0          # seconds of our 12 s allowance, leaving startup/exit slack
REQUEST_TIMEOUT = 7.0  # the service may hold a reply for up to six seconds
MIN_REQUEST = 0.5      # do not start a request with less time than this

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows development only
    fcntl = None
    import msvcrt


def remaining():
    return BUDGET - (time.monotonic() - START)


def connect(path):
    db = sqlite3.connect(path, timeout=max(remaining(), 0.1), isolation_level=None)
    return db


def set_busy(db):
    db.execute("PRAGMA busy_timeout=%d" % int(max(remaining(), 0.1) * 1000))


# --------------------------------------------------------------------------
# Posting

def apply(db, update):
    """Post update atomically. Raises on any rejection; nothing persists then."""
    from ledger import post

    set_busy(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        fresh = post(db, update)
        if fresh:
            key = update["id"]
            seq, = db.execute("SELECT seq FROM batches WHERE id=?", (key,)).fetchone()
            has_changes = db.execute(
                "SELECT 1 FROM adjustments WHERE id=? LIMIT 1", (key,)).fetchone()
            if has_changes:
                db.execute("INSERT INTO settlements(seq, confirmed) VALUES (?, 0)", (seq,))
        db.execute("COMMIT")
    except BaseException:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    return fresh


# --------------------------------------------------------------------------
# Delivery

def put(endpoint, key, changes, timeout):
    """Same wire behaviour as gateway.put, with a caller-chosen timeout."""
    conn = http.client.HTTPConnection("localhost", timeout=timeout)
    if endpoint.startswith("tcp:"):
        conn.sock = socket.create_connection(("127.0.0.1", int(endpoint[4:])), timeout)
    else:
        conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.sock.settimeout(timeout)
        conn.sock.connect(endpoint)
    try:
        conn.request("PUT", "/settlements/" + key, json.dumps(changes).encode(),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


class SenderLock:
    def __init__(self, db_path):
        self.path = db_path + ".lock"
        self.fd = None

    def acquire(self):
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            if fcntl is not None:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:  # pragma: no cover
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            os.close(fd)
            return False
        self.fd = fd
        return True

    def release(self):
        if self.fd is None:
            return
        try:
            if fcntl is not None:
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            else:  # pragma: no cover
                os.lseek(self.fd, 0, 0)
                msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
        finally:
            os.close(self.fd)
            self.fd = None


def repair(db):
    """Give any receipt with adjustments but no settlement row a pending one."""
    set_busy(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute(
            "INSERT INTO settlements(seq, confirmed) "
            "SELECT b.seq, 0 FROM batches b "
            "WHERE EXISTS (SELECT 1 FROM adjustments a WHERE a.id=b.id) "
            "AND NOT EXISTS (SELECT 1 FROM settlements s WHERE s.seq=b.seq)")
        db.execute("COMMIT")
    except BaseException:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def head(db):
    """Oldest unconfirmed settlement as (seq, id, body), or None."""
    set_busy(db)
    row = db.execute(
        "SELECT s.seq, b.id FROM settlements s JOIN batches b ON b.seq=s.seq "
        "WHERE s.confirmed=0 ORDER BY s.seq LIMIT 1").fetchone()
    if row is None:
        return None
    seq, key = row
    rows = db.execute(
        "SELECT meter, day, band, delta FROM adjustments WHERE id=?", (key,)).fetchall()
    body = sorted([list(r) for r in rows], key=lambda r: (r[0], r[1], r[2]))
    return seq, key, body


def confirm(db, seq):
    set_busy(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("UPDATE settlements SET confirmed=1 WHERE seq=? AND confirmed=0", (seq,))
        db.execute("COMMIT")
    except BaseException:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def drain(db, endpoint):
    """Send pending settlements in seq order. Return True if none remain."""
    try:
        repair(db)
    except sqlite3.Error:
        pass
    while True:
        item = head(db)
        if item is None:
            return True
        seq, key, body = item
        budget = remaining()
        if budget < MIN_REQUEST:
            return False
        try:
            status = put(endpoint, key, body, min(REQUEST_TIMEOUT, budget))
        except Exception:
            return False
        if status != 200:
            return False
        confirm(db, seq)


def deliver(db, db_path, endpoint):
    """Drain the outbox if no other sender is active. Return True if drained."""
    lock = SenderLock(db_path)
    if not lock.acquire():
        return False
    while True:
        try:
            done = drain(db, endpoint)
        except Exception:
            done = False
        finally:
            lock.release()
        if not done:
            return False
        # A concurrent apply may have committed while we held the lock and
        # skipped delivery because of it; pick that work up ourselves.
        try:
            pending = head(db) is not None
        except Exception:
            return False
        if not pending:
            return True
        if remaining() < MIN_REQUEST or not lock.acquire():
            return False


# --------------------------------------------------------------------------

def main(argv):
    if len(argv) < 3:
        print("usage: close.py apply DB SOCKET UPDATE | deliver DB SOCKET", file=sys.stderr)
        return 2
    mode, path, endpoint, *files = argv
    if mode == "apply":
        if len(files) != 1:
            print("apply needs an UPDATE file", file=sys.stderr)
            return 2
        try:
            with open(files[0], encoding="utf-8") as source:
                update = json.load(source)
            db = connect(path)
        except Exception as error:
            print("rejected: %s" % error, file=sys.stderr)
            return 1
        try:
            try:
                apply(db, update)
            except Exception as error:
                print("rejected: %s" % error, file=sys.stderr)
                return 1
            try:
                deliver(db, path, endpoint)
            except Exception:
                pass
            return 0
        finally:
            db.close()
    if mode == "deliver":
        if files:
            print("deliver takes no UPDATE", file=sys.stderr)
            return 2
        try:
            db = connect(path)
        except Exception as error:
            print("error: %s" % error, file=sys.stderr)
            return 1
        try:
            return 0 if deliver(db, path, endpoint) else 1
        except Exception as error:
            print("error: %s" % error, file=sys.stderr)
            return 1
        finally:
            db.close()
    print("unknown mode %r" % mode, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
