import fcntl
import json
import os
import sqlite3
import sys
import time

from gateway import put
from ledger import post

APPLY_DEADLINE_SECONDS = 11.2
DELIVER_DEADLINE_SECONDS = 9.5
DB_TIMEOUT_SECONDS = 10.0


def lock_path_for(db_path):
    """Return the sibling lock file path for a ledger database."""
    return os.path.realpath(db_path) + ".lock"


def try_lock(lock_fd):
    """Try to acquire an exclusive non-blocking flock; return False if busy."""
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def apply_update(db, update):
    """Post an update and create its pending settlement atomically."""
    db.execute("BEGIN IMMEDIATE")
    try:
        fresh = post(db, update)
        if fresh:
            batch_id = update["id"]
            has_adj = db.execute(
                "SELECT 1 FROM adjustments WHERE id=? LIMIT 1", (batch_id,)
            ).fetchone()
            if has_adj is not None:
                (seq,) = db.execute(
                    "SELECT seq FROM batches WHERE id=?", (batch_id,)
                ).fetchone()
                db.execute(
                    "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                    (seq,),
                )
        db.execute("COMMIT")
    except Exception:
        if db.in_transaction:
            try:
                db.execute("ROLLBACK")
            except sqlite3.Error:
                pass
        raise


def next_pending(db):
    """Fetch the earliest unconfirmed settlement and its sorted changes."""
    row = db.execute(
        "SELECT s.seq, b.id "
        "FROM settlements s "
        "JOIN batches b ON b.seq = s.seq "
        "WHERE s.confirmed = 0 "
        "ORDER BY s.seq ASC "
        "LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    seq, batch_id = row
    changes = db.execute(
        "SELECT meter, day, band, delta "
        "FROM adjustments "
        "WHERE id = ? "
        "ORDER BY meter, day, band",
        (batch_id,),
    ).fetchall()
    changes.sort(key=lambda r: (r[0], r[1], r[2]))
    return seq, batch_id, [list(r) for r in changes]


def confirm_settlement(db, seq):
    """Mark a delivered settlement as confirmed."""
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("UPDATE settlements SET confirmed = 1 WHERE seq = ?", (seq,))
        db.execute("COMMIT")
    except Exception:
        if db.in_transaction:
            try:
                db.execute("ROLLBACK")
            except sqlite3.Error:
                pass
        raise


def drain(db, db_path, endpoint, deadline):
    """Deliver pending settlements in commit order. Return True if all drained."""
    lock_file = lock_path_for(db_path)
    with open(lock_file, "a+", encoding="utf-8") as lock_fd:
        while True:
            if not try_lock(lock_fd):
                return False
            try:
                while True:
                    item = next_pending(db)
                    if item is None:
                        break
                    if time.monotonic() >= deadline:
                        return False
                    seq, batch_id, changes = item
                    if changes:
                        try:
                            status = put(endpoint, batch_id, changes)
                        except Exception:
                            return False
                        if status != 200:
                            return False
                    confirm_settlement(db, seq)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)

            if next_pending(db) is None:
                return True
            if time.monotonic() >= deadline:
                return False


def main(argv):
    start_time = time.monotonic()
    if len(argv) < 3:
        return 2
    mode, path, endpoint, *files = argv

    if mode == "apply":
        if len(files) != 1:
            return 2
        with open(files[0], "r", encoding="utf-8") as source:
            update = json.load(source)
        if not os.path.exists(path):
            return 1
        db = sqlite3.connect(path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
        try:
            apply_update(db, update)
            try:
                drain(db, path, endpoint, start_time + APPLY_DEADLINE_SECONDS)
            except Exception:
                pass
        finally:
            db.close()
        return 0

    if mode == "deliver":
        if files:
            return 2
        if not os.path.exists(path):
            return 1
        db = sqlite3.connect(path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
        try:
            ok = drain(db, path, endpoint, start_time + DELIVER_DEADLINE_SECONDS)
            return 0 if ok else 1
        finally:
            db.close()

    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
