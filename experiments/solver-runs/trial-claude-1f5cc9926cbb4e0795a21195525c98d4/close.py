import time

STARTED = time.monotonic()
BUDGET = 11.0  # seconds, leaves headroom inside the 12 second limit

import http.client
import json
import os
import socket
import sqlite3
import sys

from ledger import post

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows development only
    fcntl = None
    import msvcrt


def remaining():
    return STARTED + BUDGET - time.monotonic()


def connect(path):
    if not os.path.exists(path):
        raise FileNotFoundError(path)
    db = sqlite3.connect(path, timeout=max(0.1, remaining()), isolation_level=None)
    return db


# ---------------------------------------------------------------- sender lock

class SenderLock:
    """Non-blocking exclusive lock on a sibling file; released on exit/crash."""

    def __init__(self, path):
        self.path = path + ".lock"
        self.handle = None

    def acquire(self):
        handle = open(self.path, "a+b")
        try:
            if fcntl:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:  # pragma: no cover
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True

    def release(self):
        if self.handle is None:
            return
        try:
            if fcntl:
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            else:  # pragma: no cover
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self.handle.close()
            self.handle = None


# ---------------------------------------------------------------- gateway

def put(endpoint, key, changes, timeout):
    """Same wire behaviour as gateway.put, with a caller-bounded timeout."""
    conn = http.client.HTTPConnection("localhost", timeout=timeout)
    try:
        if endpoint.startswith("tcp:"):
            conn.sock = socket.create_connection(("127.0.0.1", int(endpoint[4:])), timeout)
        else:
            conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock.settimeout(timeout)
            conn.sock.connect(endpoint)
        conn.request("PUT", "/settlements/" + key, json.dumps(changes).encode(),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


# ---------------------------------------------------------------- delivery

def head(db):
    """Oldest unconfirmed settlement and its immutable body, or None."""
    db.execute("BEGIN")
    try:
        row = db.execute(
            "SELECT s.seq, b.id FROM settlements s JOIN batches b ON b.seq = s.seq "
            "WHERE s.confirmed = 0 ORDER BY s.seq LIMIT 1").fetchone()
        if row is None:
            return None
        seq, key = row
        changes = [list(r) for r in db.execute(
            "SELECT meter, day, band, delta FROM adjustments WHERE id = ?", (key,)).fetchall()]
    finally:
        db.execute("COMMIT")
    changes.sort(key=lambda r: (r[0], r[1], r[2]))
    return seq, key, changes


def confirm(db, seq):
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("UPDATE settlements SET confirmed = 1 WHERE seq = ? AND confirmed = 0", (seq,))
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def drain(db, endpoint, lock):
    """Deliver pending settlements in seq order. Returns True when drained."""
    while True:
        if not lock.acquire():
            return False  # another sender is active and will pick up our work
        try:
            while True:
                item = head(db)
                if item is None:
                    break
                seq, key, changes = item
                budget = remaining()
                if budget < 0.5:
                    return False
                try:
                    status = put(endpoint, key, changes, min(budget, 8.0))
                except Exception:
                    return False  # uncertain: head stays pending
                if status != 200:
                    return False
                confirm(db, seq)
        finally:
            lock.release()
        # Work committed by a caller that found us busy may have arrived
        # between our last read and releasing the lock.
        if head(db) is None:
            return True


# ---------------------------------------------------------------- commands

def apply(path, endpoint, update_file):
    with open(update_file, encoding="utf-8") as source:
        update = json.load(source)
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            fresh = post(db, update)
            if fresh:
                has_changes = db.execute(
                    "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1", (update["id"],)).fetchone()
                if has_changes:
                    db.execute(
                        "INSERT INTO settlements(seq, confirmed) "
                        "SELECT seq, 0 FROM batches WHERE id = ?", (update["id"],))
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    except BaseException:
        db.close()
        raise
    try:
        drain(db, endpoint, SenderLock(path))
    except Exception:
        pass  # posting is committed; delivery stays pending for later
    finally:
        db.close()
    return 0


def deliver(path, endpoint):
    db = connect(path)
    try:
        return 0 if drain(db, endpoint, SenderLock(path)) else 1
    finally:
        db.close()


def main(argv):
    if len(argv) < 3:
        return 2
    mode, path, endpoint, *files = argv
    try:
        if mode == "apply" and len(files) == 1:
            return apply(path, endpoint, files[0])
        if mode == "deliver" and not files:
            return deliver(path, endpoint)
    except Exception as error:
        print(f"{mode} failed: {error}", file=sys.stderr)
        return 1
    print("usage: close.py apply DB SOCKET UPDATE | deliver DB SOCKET", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
