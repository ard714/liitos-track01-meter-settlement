import time

_START_TIME = time.monotonic()

import fcntl
import json
import os
import sqlite3
import sys

from gateway import put
from ledger import post

_BUDGET_DEADLINE = _START_TIME + 11.2
_LOCK_WAIT_SECONDS = 0.05


def _acquire_sender_lock(db_path):
    """Acquire an exclusive non-blocking (briefly retried) flock on the sibling lock file."""
    lock_path = db_path + ".lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    wait_until = time.monotonic() + _LOCK_WAIT_SECONDS
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.monotonic() >= wait_until:
                os.close(fd)
                return None
            time.sleep(0.005)


def _release_sender_lock(fd):
    """Release and close the sender lock file descriptor."""
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _rollback_quietly(db):
    if db.in_transaction:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass


def _apply_update(db, update):
    """Commit update and any required unconfirmed settlement row atomically."""
    db.execute("BEGIN IMMEDIATE")
    try:
        fresh = post(db, update)
        if fresh:
            batch_id = update["id"]
            seq = db.execute(
                "SELECT seq FROM batches WHERE id = ?",
                (batch_id,),
            ).fetchone()[0]
            has_adj = db.execute(
                "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                (batch_id,),
            ).fetchone()
            if has_adj is not None:
                db.execute(
                    "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                    (seq,),
                )
        db.execute("COMMIT")
    except Exception:
        _rollback_quietly(db)
        raise


def _deliver_pending(db, db_path, endpoint):
    """Deliver unconfirmed settlements in seq order. Return True only when fully drained."""
    lock_fd = _acquire_sender_lock(db_path)
    if lock_fd is None:
        return False
    slow_calls = 0
    max_slow_duration = 0.0
    try:
        while True:
            row = db.execute(
                "SELECT s.seq, b.id "
                "FROM settlements s "
                "JOIN batches b ON b.seq = s.seq "
                "WHERE s.confirmed = 0 "
                "ORDER BY s.seq ASC LIMIT 1"
            ).fetchone()
            if row is None:
                return True

            remaining = _BUDGET_DEADLINE - time.monotonic()
            needed = 0.8 if slow_calls < 2 else min(6.1, max(0.8, max_slow_duration * 1.2))
            if remaining <= needed:
                return False

            seq, batch_id = row
            changes = [
                list(r)
                for r in db.execute(
                    "SELECT meter, day, band, delta "
                    "FROM adjustments "
                    "WHERE id = ? "
                    "ORDER BY meter ASC, day ASC, band ASC",
                    (batch_id,),
                )
            ]
            changes.sort(key=lambda r: (r[0], r[1], r[2]))

            t0 = time.monotonic()
            try:
                status = put(endpoint, batch_id, changes)
            except Exception:
                return False
            duration = time.monotonic() - t0
            if duration >= 1.0:
                slow_calls += 1
                if duration > max_slow_duration:
                    max_slow_duration = duration

            if status != 200:
                return False

            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    "UPDATE settlements SET confirmed = 1 WHERE seq = ?",
                    (seq,),
                )
                db.execute("COMMIT")
            except Exception:
                _rollback_quietly(db)
                return False
    finally:
        _release_sender_lock(lock_fd)


def main(argv):
    if len(argv) < 4:
        return 1
    mode = argv[1]
    db_path = argv[2]
    endpoint = argv[3]

    if mode == "apply":
        if len(argv) != 5:
            return 1
        update_path = argv[4]
        try:
            with open(update_path, "r", encoding="utf-8") as source:
                update = json.load(source)
        except Exception:
            return 1
    elif mode == "deliver":
        if len(argv) != 4:
            return 1
        update = None
    else:
        return 1

    if not os.path.exists(db_path):
        return 1

    db = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        if mode == "apply":
            try:
                _apply_update(db, update)
            except Exception:
                return 1
            _deliver_pending(db, db_path, endpoint)
            return 0
        return 0 if _deliver_pending(db, db_path, endpoint) else 1
    except Exception:
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
