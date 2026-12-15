"""Settlement worker.

  python close.py apply DB SOCKET UPDATE
  python close.py deliver DB SOCKET

Posting (receipt, bills, adjustments and the settlement row) happens in one
SQLite IMMEDIATE transaction.  Delivery runs afterwards, outside any database
transaction, under an exclusive non-blocking lock on a sibling lock file so
that only one sender is active.  Settlements are delivered strictly in
batches.seq order; an unacknowledged head blocks everything after it.
"""
import time

START = time.monotonic()
DEADLINE = START + 11.0          # 12 s total budget, keep a safety margin

import fcntl
import http.client
import json
import os
import socket
import sqlite3
import sys

from ledger import post


def remaining():
    return DEADLINE - time.monotonic()


def connect(path):
    db = sqlite3.connect(path, timeout=max(0.1, remaining() - 0.5),
                         isolation_level=None)
    return db


# ---------------------------------------------------------------- posting

def apply(path, update_path):
    with open(update_path, encoding="utf-8") as source:
        update = json.load(source)
    db = connect(path)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            fresh = post(db, update)
            if fresh:
                (seq,) = db.execute("SELECT seq FROM batches WHERE id=?",
                                    (update["id"],)).fetchone()
                (count,) = db.execute("SELECT COUNT(*) FROM adjustments WHERE id=?",
                                      (update["id"],)).fetchone()
                if count:
                    db.execute("INSERT INTO settlements(seq,confirmed) VALUES (?,0)",
                               (seq,))
            db.execute("COMMIT")
        except BaseException:
            try:
                db.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
    finally:
        db.close()


# ---------------------------------------------------------------- delivery

def put(endpoint, key, body, timeout):
    """Same request as gateway.put, but with a caller-chosen timeout."""
    conn = http.client.HTTPConnection("localhost", timeout=timeout)
    try:
        if endpoint.startswith("tcp:"):
            conn.sock = socket.create_connection(("127.0.0.1", int(endpoint[4:])),
                                                 timeout)
        else:
            conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock.settimeout(timeout)
            conn.sock.connect(endpoint)
        conn.request("PUT", "/settlements/" + key, body,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


def head(db):
    """Oldest unconfirmed settlement as (seq, id, body) or None."""
    row = db.execute(
        "SELECT s.seq, b.id FROM settlements s JOIN batches b ON b.seq = s.seq"
        " WHERE s.confirmed = 0 ORDER BY s.seq LIMIT 1").fetchone()
    if row is None:
        return None
    seq, key = row
    changes = db.execute(
        "SELECT meter,day,band,delta FROM adjustments WHERE id=?"
        " ORDER BY meter,day,band", (key,)).fetchall()
    body = json.dumps([list(c) for c in changes]).encode()
    return seq, key, body


def pending(path):
    db = connect(path)
    try:
        return head(db) is not None
    finally:
        db.close()


def drain(path, endpoint):
    """Return True if fully drained, False if busy, failed or out of time."""
    lock_path = path + ".lock"
    while True:
        fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o666)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False                      # another sender is active
            db = connect(path)
            try:
                while True:
                    item = head(db)
                    if item is None:
                        break
                    seq, key, body = item
                    budget = remaining()
                    if budget < 0.5:
                        return False
                    try:
                        status = put(endpoint, key, body, min(7.0, budget))
                    except Exception:
                        return False              # uncertain; head stays pending
                    if status != 200:
                        return False
                    db.execute("UPDATE settlements SET confirmed=1"
                               " WHERE seq=? AND confirmed=0", (seq,))
            finally:
                db.close()
        finally:
            os.close(fd)                          # releases the lock
        # Another process may have committed work while we held the lock and
        # skipped delivery because we were active; pick it up.
        try:
            if not pending(path):
                return True
        except sqlite3.Error:
            return False
        if remaining() < 0.5:
            return False


# ---------------------------------------------------------------- main

def main(argv):
    if len(argv) < 3:
        return 2
    mode, path, endpoint, *files = argv
    if mode == "apply":
        if len(files) != 1:
            return 2
        try:
            apply(path, files[0])
        except Exception as error:
            print(f"rejected: {error}", file=sys.stderr)
            return 1
        try:
            drain(path, endpoint)
        except Exception as error:
            print(f"delivery deferred: {error}", file=sys.stderr)
        return 0
    if mode == "deliver":
        if files:
            return 2
        try:
            return 0 if drain(path, endpoint) else 1
        except Exception as error:
            print(f"delivery failed: {error}", file=sys.stderr)
            return 1
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
