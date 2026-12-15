import time

_T0 = time.monotonic()

import json
import os
import sqlite3
import sys

from ledger import post
from gateway import put

BUDGET = 11.0          # seconds of the 12 s budget we allow ourselves (startup margin)
PUT_COST = 6.7         # worst-case duration of one gateway call (6 s hold + margin)
APPLY_LOCK_WAIT = 0.3  # brief wait for a sender that is just finishing

DEADLINE = _T0 + BUDGET


def remaining():
    return DEADLINE - time.monotonic()


def set_busy(db, seconds):
    ms = max(0, int(seconds * 1000))
    db.execute("PRAGMA busy_timeout=%d" % ms)


# ---------------------------------------------------------------- sender lock

class SenderLock:
    """Exclusive, crash-safe sender lock on a sibling file (released by the OS on exit)."""

    def __init__(self, db_path):
        self.path = db_path + ".lock"
        self.fh = None

    def try_acquire(self):
        fh = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self.fh = fh
        return True

    def acquire(self, wait):
        end = time.monotonic() + wait
        while True:
            if self.try_acquire():
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.02)

    def release(self):
        if self.fh is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self.fh.seek(0)
                msvcrt.locking(self.fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        self.fh.close()
        self.fh = None


# ---------------------------------------------------------------- delivery

def next_pending(db):
    return db.execute(
        "SELECT s.seq, b.id FROM settlements s JOIN batches b ON b.seq = s.seq "
        "WHERE s.confirmed = 0 ORDER BY s.seq LIMIT 1"
    ).fetchone()


def frozen_body(db, key):
    rows = [[m, d, b, n] for m, d, b, n in db.execute(
        "SELECT meter, day, band, delta FROM adjustments WHERE id = ?", (key,))]
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return rows


def confirm(db, seq):
    set_busy(db, remaining() - 0.1)
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE settlements SET confirmed = 1 WHERE seq = ? AND confirmed = 0", (seq,))
        db.execute("COMMIT")
        return True
    except Exception:
        try:
            db.execute("ROLLBACK")
        except Exception:
            pass
        return False


def drain(db, endpoint):
    """Deliver outstanding settlements in seq order. True iff fully drained.

    Must be called while holding the sender lock. Never holds a database
    lock while waiting on the gateway.
    """
    while True:
        set_busy(db, max(0.0, remaining() - 0.1))
        try:
            head = next_pending(db)
            if head is None:
                return True
            seq, key = head
            body = frozen_body(db, key)
        except Exception:
            return False
        if remaining() < PUT_COST:
            return False                      # budget: leave head pending
        try:
            status = put(endpoint, key, body)
        except Exception:
            return False                      # uncertain: head stays pending
        if status != 200:
            return False                      # only 200 acknowledges
        if not confirm(db, seq):
            return False                      # resend later is idempotent


def try_deliver(db, db_path, endpoint, wait):
    """Returns True if drained, False if busy/unsuccessful."""
    lock = SenderLock(db_path)
    try:
        if not lock.acquire(wait):
            return False
    except Exception:
        return False
    try:
        return drain(db, endpoint)
    finally:
        lock.release()


# ---------------------------------------------------------------- commands

def connect(path):
    db = sqlite3.connect(path, timeout=max(0.1, remaining() - 1.0),
                         isolation_level=None)
    return db


def do_apply(path, endpoint, update_path):
    try:
        with open(update_path, encoding="utf-8") as source:
            update = json.load(source)
    except Exception:
        return 1
    try:
        db = connect(path)
    except Exception:
        return 1
    try:
        try:
            set_busy(db, remaining() - 1.0)
            db.execute("BEGIN IMMEDIATE")
            fresh = post(db, update)
            if fresh:
                db.execute(
                    "INSERT INTO settlements(seq, confirmed) "
                    "SELECT seq, 0 FROM batches WHERE id = ? "
                    "AND EXISTS (SELECT 1 FROM adjustments WHERE id = ?)",
                    (update["id"], update["id"]))
            db.execute("COMMIT")
        except Exception:
            try:
                db.execute("ROLLBACK")
            except Exception:
                pass
            return 1                         # rejected: nothing posted, nothing sent
        # Committed (or matching retry): try to clear outstanding work.
        try:
            try_deliver(db, path, endpoint, APPLY_LOCK_WAIT)
        except Exception:
            pass
        return 0                             # exit status reflects posting only
    finally:
        try:
            db.close()
        except Exception:
            pass


def do_deliver(path, endpoint):
    try:
        db = connect(path)
    except Exception:
        return 1
    try:
        return 0 if try_deliver(db, path, endpoint, 0.0) else 1
    except Exception:
        return 1
    finally:
        try:
            db.close()
        except Exception:
            pass


def main(argv):
    if len(argv) < 3:
        return 2
    mode, path, endpoint, *files = argv
    if mode == "apply" and len(files) == 1:
        return do_apply(path, endpoint, files[0])
    if mode == "deliver" and not files:
        return do_deliver(path, endpoint)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
