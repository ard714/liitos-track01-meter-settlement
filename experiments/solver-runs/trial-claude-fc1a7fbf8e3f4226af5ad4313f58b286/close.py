"""Settlement worker.

python close.py apply DB SOCKET UPDATE
python close.py deliver DB SOCKET

Posting (receipt, bills, adjustments and the settlement outbox row) happens in
one SQLite transaction. Delivery runs afterwards, outside any database
transaction, under an exclusive non-blocking lock on a sibling lock file so that
only one sender is active and receipts are delivered strictly in seq order.
"""
import time

START = time.monotonic()

import http.client
import json
import os
import socket
import sqlite3
import sys

from ledger import post

BUDGET = 10.8          # seconds of the 12 s invocation budget we allow ourselves
REQUEST_TIMEOUT = 7.0  # gateway may hold a reply for up to six seconds
MIN_REQUEST = 0.5      # do not start a request with less time than this left


def remaining():
    return BUDGET - (time.monotonic() - START)


def connect(path):
    db = sqlite3.connect(path, timeout=max(1.0, remaining() - 0.5),
                         isolation_level=None)
    return db


# ---------------------------------------------------------------- posting

def apply(path, update_path):
    with open(update_path, encoding="utf-8") as source:
        update = json.load(source)
    db = connect(path)
    try:
        try:
            db.execute("BEGIN IMMEDIATE")
        except sqlite3.Error:
            # Cannot write (locked out or read-only). A matching retry of an
            # already committed receipt is still a success.
            saved = db.execute("SELECT payload FROM batches WHERE id=?",
                               (update["id"],)).fetchall()
            if saved and json.loads(saved[0][0]) == update:
                return db, True
            raise
        try:
            fresh = post(db, update)
            if fresh:
                seq = db.execute("SELECT seq FROM batches WHERE id=?",
                                 (update["id"],)).fetchall()[0][0]
                has = db.execute("SELECT 1 FROM adjustments WHERE id=? LIMIT 1",
                                 (update["id"],)).fetchall()
                if has:
                    db.execute("INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                               (seq,))
            db.execute("COMMIT")
        except BaseException:
            try:
                db.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
    except BaseException:
        db.close()
        raise
    return db, True


# ---------------------------------------------------------------- delivery

def send(endpoint, key, body, timeout):
    conn = http.client.HTTPConnection("localhost", timeout=timeout)
    try:
        if endpoint.startswith("tcp:"):
            conn.sock = socket.create_connection(("127.0.0.1", int(endpoint[4:])), timeout)
        else:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock = sock
            sock.settimeout(timeout)
            sock.connect(endpoint)
        conn.request("PUT", "/settlements/" + key, body,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


def head(db):
    rows = db.execute(
        "SELECT s.seq, b.id FROM settlements s JOIN batches b ON b.seq = s.seq "
        "WHERE s.confirmed = 0 ORDER BY s.seq LIMIT 1").fetchall()
    return rows[0] if rows else None


def drain(db, endpoint):
    """Deliver pending settlements in order. Returns True when fully drained."""
    while True:
        item = head(db)
        if item is None:
            return True
        seq, key = item
        rows = db.execute(
            "SELECT meter, day, band, delta FROM adjustments WHERE id=? "
            "ORDER BY meter, day, band", (key,)).fetchall()
        body = json.dumps([list(r) for r in rows]).encode()
        left = remaining()
        if left < MIN_REQUEST:
            return False
        try:
            status = send(endpoint, key, body, min(REQUEST_TIMEOUT, left))
        except Exception:
            return False
        if status != 200:
            return False
        try:
            db.execute("UPDATE settlements SET confirmed=1 WHERE seq=? AND confirmed=0",
                       (seq,))
        except sqlite3.Error:
            return False


class SenderLock:
    def __init__(self, path):
        self.fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o644)

    def acquire(self):
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def release(self):
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(self.fd, 0, 0)
                msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fd, fcntl.LOCK_UN)
        except OSError:
            pass


def deliver(db, path, endpoint):
    """Try to clear outstanding work. True only if fully drained."""
    lock = SenderLock(path)
    while True:
        if not lock.acquire():
            return False
        try:
            done = drain(db, endpoint)
        finally:
            lock.release()
        if not done:
            return False
        # Work committed by another process while we held the lock would have
        # been skipped by its owner; pick it up if we still have time.
        if head(db) is None:
            return True
        if remaining() < MIN_REQUEST:
            return False


# ---------------------------------------------------------------- main

def main(argv):
    if len(argv) < 3:
        return 2
    mode, path, endpoint, *files = argv
    if mode == "apply" and len(files) == 1:
        try:
            db, _ = apply(path, files[0])
        except Exception as exc:
            print("apply rejected: %s" % exc, file=sys.stderr)
            return 1
        try:
            deliver(db, path, endpoint)
        except Exception as exc:
            print("delivery deferred: %s" % exc, file=sys.stderr)
        finally:
            db.close()
        return 0
    if mode == "deliver" and not files:
        try:
            db = connect(path)
            try:
                ok = deliver(db, path, endpoint)
            finally:
                db.close()
        except Exception as exc:
            print("deliver failed: %s" % exc, file=sys.stderr)
            return 1
        return 0 if ok else 1
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
