import time

STARTED = time.monotonic()

import http.client
import json
import os
import socket
import sqlite3
import sys

from ledger import post

# Total wall budget is 12 s including interpreter startup; keep a margin.
DEADLINE = STARTED + 11.0
HOLD = 6.5  # the service may withhold a reply for up to six seconds


def remaining():
    return DEADLINE - time.monotonic()


def connect(path):
    db = sqlite3.connect(path, timeout=max(0.1, remaining() - 0.5),
                         isolation_level=None)
    db.execute("PRAGMA busy_timeout=%d" % int(max(0.1, remaining() - 0.5) * 1000))
    return db


# ---------------------------------------------------------------- sender lock

class SenderLock:
    """Advisory, non-blocking lock on a sibling file; released on exit/crash."""

    def __init__(self, db_path):
        self.path = db_path + ".lock"
        self.handle = None

    def acquire(self):
        handle = open(self.path, "a+b")
        try:
            try:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except ImportError:  # Windows development fallback
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            handle.close()
            return False
        self.handle = handle
        return True

    def release(self):
        if self.handle is not None:
            try:
                try:
                    import fcntl
                    fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
                except ImportError:
                    import msvcrt
                    self.handle.seek(0)
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            finally:
                self.handle.close()
                self.handle = None


# ---------------------------------------------------------------- transport

def put(endpoint, key, changes, timeout):
    """HTTP PUT /settlements/<key>; returns the status or raises."""
    conn = http.client.HTTPConnection("localhost", timeout=timeout)
    try:
        if endpoint.startswith("tcp:"):
            conn.sock = socket.create_connection(("127.0.0.1", int(endpoint[4:])), timeout)
        else:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock = sock
            sock.settimeout(timeout)
            sock.connect(endpoint)
        body = json.dumps(changes).encode()
        conn.request("PUT", "/settlements/" + key, body,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        return response.status
    finally:
        conn.close()


class _Expired(Exception):
    pass


def bounded_put(endpoint, key, changes, timeout):
    """put() with a hard wall-clock cap (socket timeouts are per operation)."""
    try:
        import signal
        signal.setitimer  # noqa: B018  (absent on Windows)
    except (ImportError, AttributeError):
        return put(endpoint, key, changes, timeout)

    def expire(*_):
        raise _Expired()

    old = signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        return put(endpoint, key, changes, timeout)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


# ---------------------------------------------------------------- delivery

def pending_head(db):
    row = db.execute(
        "SELECT s.seq, b.id FROM settlements s JOIN batches b ON b.seq = s.seq "
        "WHERE s.confirmed = 0 ORDER BY s.seq LIMIT 1").fetchone()
    return row


def body_for(db, key):
    rows = [[m, d, b, n] for m, d, b, n in db.execute(
        "SELECT meter, day, band, delta FROM adjustments WHERE id = ?", (key,))]
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return rows


def drain(db, endpoint):
    """Deliver unconfirmed settlements in seq order. Caller holds the sender
    lock. Returns True when nothing remains outstanding."""
    while True:
        head = pending_head(db)
        if head is None:
            return True
        seq, key = head
        changes = body_for(db, key)
        budget = remaining()
        if budget < 0.3:
            return False
        try:
            status = bounded_put(endpoint, key, changes, min(HOLD, budget))
        except BaseException as exc:  # timeouts, refused, missing socket ...
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            return False
        if status != 200:
            return False
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE settlements SET confirmed = 1 "
                       "WHERE seq = ? AND confirmed = 0", (seq,))
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            return False


def deliver(db_path, endpoint):
    """Try to clear outstanding work. Returns True only if fully drained."""
    lock = SenderLock(db_path)
    if not lock.acquire():
        return False
    db = None
    try:
        db = connect(db_path)
        while True:
            done = drain(db, endpoint)
            lock.release()
            if not done:
                return False
            # A concurrent apply may have committed while we held the lock
            # and given up on sending; pick its work up now.
            if pending_head(db) is None:
                return True
            if remaining() < 0.3 or not lock.acquire():
                return False
    finally:
        lock.release()
        if db is not None:
            db.close()


# ---------------------------------------------------------------- apply

def apply(db_path, update_path):
    """Post the update atomically. Returns True if committed (new or retry)."""
    with open(update_path, encoding="utf-8") as source:
        update = json.load(source)
    if not isinstance(update, dict):
        raise ValueError("update must be an object")
    db = connect(db_path)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            fresh = post(db, update)
            if fresh:
                key = update["id"]
                (seq,) = db.execute("SELECT seq FROM batches WHERE id = ?",
                                    (key,)).fetchone()
                changed = db.execute("SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                                     (key,)).fetchone()
                if changed:
                    db.execute("INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                               (seq,))
            db.execute("COMMIT")
        except BaseException:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            raise
    finally:
        db.close()
    return True


def main(argv):
    if len(argv) < 3:
        print("usage: close.py apply DB SOCKET UPDATE | deliver DB SOCKET",
              file=sys.stderr)
        return 2
    mode, db_path, endpoint, *rest = argv
    if mode == "apply" and len(rest) == 1:
        try:
            apply(db_path, rest[0])
        except Exception as exc:
            print("rejected: %s" % exc, file=sys.stderr)
            return 1
        try:
            deliver(db_path, endpoint)
        except Exception as exc:
            print("delivery deferred: %s" % exc, file=sys.stderr)
        return 0
    if mode == "deliver" and not rest:
        try:
            ok = deliver(db_path, endpoint)
        except Exception as exc:
            print("delivery failed: %s" % exc, file=sys.stderr)
            return 1
        return 0 if ok else 1
    print("bad arguments", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
