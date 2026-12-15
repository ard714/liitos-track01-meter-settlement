#!/usr/bin/env python3
"""Billing settlement worker.

    python close.py apply   DB SOCKET UPDATE
    python close.py deliver DB SOCKET

Design: transactional outbox + single ordered sender.
  * apply posts the receipt, bills, adjustments and its settlements row in
    ONE SQLite transaction; nothing leaves the process before COMMIT.
  * Delivery runs only after commit, holds no database lock while waiting on
    the network, and is serialized by an advisory lock on a sibling file.
  * The sender always works on the lowest unconfirmed settlement seq and
    stops at the first one that is not acknowledged with 200, so commit order
    is preserved even when an earlier delivery is uncertain.
  * Bodies are rebuilt from the frozen per-receipt adjustments rows, so a
    resend is byte-for-byte the same effect and the gateway deduplicates it.
"""
import http.client
import json
import os
import re
import socket
import sqlite3
import sys
import time
from urllib.parse import quote

START = time.monotonic()
BUDGET = 11.0          # contract allows 12 s per invocation; keep a margin
MIN_SEND_WINDOW = 1.0  # do not start a request with less time than this

ID_RE = re.compile(r"[A-Za-z0-9_-]+")


def remaining():
    return START + BUDGET - time.monotonic()


# --------------------------------------------------------------------------
# Input validation
# --------------------------------------------------------------------------

def _reject_constant(name):
    raise ValueError("non-finite number %s" % name)


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate key %r" % k)
        out[k] = v
    return out


def _is_int(v):
    return type(v) is int  # excludes bool and float


def _plain(value):
    """Every number must be a true integer anywhere in the document."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("numbers must be integers")
    if isinstance(value, dict):
        for v in value.values():
            _plain(v)
    elif isinstance(value, list):
        for v in value:
            _plain(v)
    elif not (value is None or isinstance(value, (int, str))):
        raise ValueError("unexpected JSON value")


def _rows(update, field, shape, required):
    if field not in update:
        if required:
            raise ValueError("missing %s" % field)
        return
    rows = update[field]
    if not isinstance(rows, list):
        raise ValueError("%s must be an array" % field)
    for row in rows:
        if not isinstance(row, list) or len(row) != len(shape):
            raise ValueError("malformed %s entry" % field)
        for item, check in zip(row, shape):
            if not check(item):
                raise ValueError("malformed %s entry" % field)


def _name(v):
    return isinstance(v, str) and v != ""


def _nonneg(v):
    return _is_int(v) and v >= 0


def validate(update):
    if not isinstance(update, dict):
        raise ValueError("update must be an object")
    _plain(update)
    key = update.get("id")
    if not isinstance(key, str) or not ID_RE.fullmatch(key):
        raise ValueError("invalid id")
    _rows(update, "readings", (_name, _is_int, _nonneg, _nonneg), True)
    _rows(update, "resets", (_name, _is_int), True)
    _rows(update, "offsets", (_is_int, _is_int), False)
    _rows(update, "bands", (_is_int, _name), False)
    _rows(update, "controls", (_name, _name, _nonneg), False)


def load_update(file):
    with open(file, encoding="utf-8") as source:
        text = source.read()
    update = json.loads(text, parse_constant=_reject_constant,
                        object_pairs_hook=_no_duplicates)
    validate(update)
    return update


# --------------------------------------------------------------------------
# Database
# --------------------------------------------------------------------------

def connect(path):
    uri = "file:%s?mode=rw" % quote(os.path.abspath(path))
    db = sqlite3.connect(uri, uri=True, isolation_level=None,
                         timeout=max(0.1, remaining() - 0.5))
    return db


def set_busy(db):
    ms = int(max(0.1, remaining() - 0.3) * 1000)
    db.execute("PRAGMA busy_timeout=%d" % ms)


def head(db):
    return db.execute(
        "SELECT s.seq, b.id FROM settlements s JOIN batches b ON b.seq = s.seq"
        " WHERE s.confirmed = 0 ORDER BY s.seq LIMIT 1").fetchone()


def body_for(db, key):
    rows = [[m, d, b, n] for m, d, b, n in db.execute(
        "SELECT meter, day, band, delta FROM adjustments WHERE id = ?", (key,))]
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return rows


# --------------------------------------------------------------------------
# Sender lock (sibling file, released automatically if the process dies)
# --------------------------------------------------------------------------

def acquire_sender(path):
    try:
        fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o644)
    except OSError:
        return None
    try:
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:  # Windows development
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        return fd
    except OSError:
        os.close(fd)
        return None


def release_sender(fd):
    try:
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
        except ImportError:
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    except OSError:
        pass
    finally:
        os.close(fd)


# --------------------------------------------------------------------------
# Gateway (same wire behaviour as gateway.put, but deadline-aware timeout)
# --------------------------------------------------------------------------

def put(endpoint, key, changes, timeout):
    conn = http.client.HTTPConnection("localhost", timeout=timeout)
    if endpoint.startswith("tcp:"):
        conn.sock = socket.create_connection(("127.0.0.1", int(endpoint[4:])),
                                             timeout)
    else:
        conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.sock.settimeout(timeout)
        conn.sock.connect(endpoint)
    try:
        conn.request("PUT", "/settlements/" + key,
                     json.dumps(changes).encode(),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


def drain(path, endpoint):
    """True: queue empty. False: stopped on an unconfirmed head. None: busy."""
    lock = acquire_sender(path)
    if lock is None:
        return None
    try:
        db = connect(path)
        try:
            while True:
                row = head(db)
                if row is None:
                    return True
                seq, key = row
                changes = body_for(db, key)
                window = remaining()
                if window < MIN_SEND_WINDOW:
                    return False
                try:
                    status = put(endpoint, key, changes,
                                 min(window - 0.5, 10.0))
                except Exception:
                    return False      # uncertain: retry this head later
                if status != 200:
                    return False      # uncertain or refused: keep order
                set_busy(db)
                db.execute("UPDATE settlements SET confirmed = 1"
                           " WHERE seq = ? AND confirmed = 0", (seq,))
        finally:
            db.close()
    except Exception:
        return False
    finally:
        release_sender(lock)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def apply(path, endpoint, file):
    try:
        update = load_update(file)
    except Exception as exc:
        print("rejected: %s" % exc, file=sys.stderr)
        return 2

    from ledger import post

    try:
        db = connect(path)
    except Exception as exc:
        print("database unavailable: %s" % exc, file=sys.stderr)
        return 2
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            fresh = post(db, update)
            if fresh:
                seq = db.execute("SELECT seq FROM batches WHERE id = ?",
                                 (update["id"],)).fetchone()[0]
                changed = db.execute(
                    "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                    (update["id"],)).fetchone()
                if changed:
                    db.execute("INSERT INTO settlements(seq, confirmed)"
                               " VALUES (?, 0)", (seq,))
            db.execute("COMMIT")
        except BaseException:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
    except Exception as exc:
        print("rejected: %s" % exc, file=sys.stderr)
        return 2
    finally:
        db.close()

    # Committed: delivery problems never change the exit status.
    try:
        drain(path, endpoint)
    except Exception:
        pass
    return 0


def deliver(path, endpoint):
    try:
        return 0 if drain(path, endpoint) is True else 1
    except Exception:
        return 1


def main(argv):
    if len(argv) == 4 and argv[0] == "apply":
        return apply(argv[1], argv[2], argv[3])
    if len(argv) == 3 and argv[0] == "deliver":
        return deliver(argv[1], argv[2])
    print("usage: close.py apply DB SOCKET UPDATE | deliver DB SOCKET",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
