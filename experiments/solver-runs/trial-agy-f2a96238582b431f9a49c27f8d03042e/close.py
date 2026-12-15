import fcntl
import json
import os
import signal
import sqlite3
import sys
import time
from gateway import put
from ledger import post

BUDGET_SECONDS = 10.8
MAX_SQLITE_TIMEOUT = 8.0


class BudgetExpired(Exception):
    """Raised when the invocation delivery budget expires."""


def open_db(db_path, timeout):
    """Open SQLite connection with explicit transaction control."""
    db = sqlite3.connect(db_path, timeout=timeout, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def apply_update(db_path, update_path, deadline):
    """Validate and atomically record an update and its initial settlement state."""
    with open(update_path, "r", encoding="utf-8") as source:
        update = json.load(source)
    timeout = max(0.5, min(MAX_SQLITE_TIMEOUT, deadline - time.monotonic()))
    db = open_db(db_path, timeout)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            fresh = post(db, update)
            if fresh:
                key = update["id"]
                has_changes = (
                    db.execute(
                        "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                        (key,),
                    ).fetchone()
                    is not None
                )
                if has_changes:
                    seq_row = db.execute(
                        "SELECT seq FROM batches WHERE id = ?",
                        (key,),
                    ).fetchone()
                    if seq_row is None:
                        raise RuntimeError(f"missing batch sequence for {key}")
                    db.execute(
                        "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                        (seq_row[0],),
                    )
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                try:
                    db.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            raise
    finally:
        db.close()


def next_pending(db_path, timeout):
    """Return the oldest unconfirmed settlement (seq, key, sorted changes) or None."""
    db = open_db(db_path, timeout)
    try:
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
        seq, key = row
        changes = db.execute(
            "SELECT meter, day, band, delta "
            "FROM adjustments "
            "WHERE id = ? "
            "ORDER BY meter, day, band",
            (key,),
        ).fetchall()
        changes.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
        return seq, key, changes
    finally:
        db.close()


def confirm_settlement(db_path, seq, timeout):
    """Mark a delivered settlement as confirmed."""
    db = open_db(db_path, timeout)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute(
                "UPDATE settlements SET confirmed = 1 WHERE seq = ?",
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
    finally:
        db.close()


def put_with_budget(endpoint, key, changes, deadline):
    """Call gateway.put bounded by the remaining invocation budget."""
    remaining = deadline - time.monotonic()
    if remaining <= 0.05:
        raise BudgetExpired("delivery budget expired")
    if not hasattr(signal, "SIGALRM"):
        return put(endpoint, key, changes)

    def _on_alarm(signum, frame):
        raise BudgetExpired("delivery budget expired")

    old_handler = signal.signal(signal.SIGALRM, _on_alarm)
    try:
        signal.setitimer(signal.ITIMER_REAL, remaining)
        try:
            return put(endpoint, key, changes)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
    finally:
        signal.signal(signal.SIGALRM, old_handler)


def drain_settlements(db_path, endpoint, deadline):
    """Deliver unconfirmed settlements in commit order while holding the sender lock."""
    lock_path = f"{db_path}.lock"
    while True:
        lock_fd = None
        locked = False
        try:
            lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
            except BlockingIOError:
                return False

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0.05:
                    item = next_pending(db_path, 0.5)
                    return item is None

                timeout = max(0.5, min(MAX_SQLITE_TIMEOUT, remaining))
                item = next_pending(db_path, timeout)
                if item is None:
                    break
                seq, key, changes = item
                status = put_with_budget(endpoint, key, changes, deadline)
                if status != 200:
                    return False
                confirm_timeout = max(0.5, min(MAX_SQLITE_TIMEOUT, deadline - time.monotonic()))
                confirm_settlement(db_path, seq, confirm_timeout)
        except Exception:
            return False
        finally:
            if locked:
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_UN)
                except OSError:
                    pass
            if lock_fd is not None:
                os.close(lock_fd)

        # Re-check after releasing the lock in case a concurrent apply committed
        # while we were draining and skipped delivery because the lock was held.
        try:
            remaining = deadline - time.monotonic()
            item = next_pending(db_path, max(0.5, min(MAX_SQLITE_TIMEOUT, remaining)))
            if item is None:
                return True
            if remaining <= 0.05:
                return False
        except Exception:
            return False


def main():
    deadline = time.monotonic() + BUDGET_SECONDS
    args = sys.argv[1:]
    if len(args) < 3:
        return 1
    mode, db_path, endpoint, *files = args
    if mode == "apply":
        if len(files) != 1:
            return 1
        try:
            apply_update(db_path, files[0], deadline)
        except Exception as exc:
            print(exc, file=sys.stderr)
            return 1
        drain_settlements(db_path, endpoint, deadline)
        return 0
    if mode == "deliver":
        if files:
            return 1
        return 0 if drain_settlements(db_path, endpoint, deadline) else 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
