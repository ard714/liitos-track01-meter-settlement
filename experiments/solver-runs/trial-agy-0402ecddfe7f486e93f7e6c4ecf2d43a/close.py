import fcntl
import json
import os
import signal
import sqlite3
import sys
import time
from gateway import put
from ledger import post

START_TIME = time.monotonic()
DEADLINE_SECONDS = 11.0
DB_TIMEOUT_SECONDS = 10.0


def _budget_alarm_handler(signum, frame):
    raise TimeoutError("delivery budget expired")


def _put_with_budget(endpoint, key, changes, deadline):
    """Call gateway.put bounded by the remaining invocation deadline."""
    remaining = deadline - time.monotonic()
    if remaining <= 0.05:
        raise TimeoutError("delivery budget expired")
    if not hasattr(signal, "SIGALRM"):
        return put(endpoint, key, changes)
    old_handler = signal.signal(signal.SIGALRM, _budget_alarm_handler)
    try:
        signal.setitimer(signal.ITIMER_REAL, remaining)
        try:
            return put(endpoint, key, changes)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
    finally:
        signal.signal(signal.SIGALRM, old_handler)


def _post_update(db, update):
    """Apply update atomically with its settlement outbox row if changed."""
    db.execute("BEGIN IMMEDIATE")
    try:
        fresh = post(db, update)
        if fresh:
            batch_id = update["id"]
            has_adj = db.execute(
                "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                (batch_id,),
            ).fetchone()
            if has_adj is not None:
                seq = db.execute(
                    "SELECT seq FROM batches WHERE id = ?",
                    (batch_id,),
                ).fetchone()[0]
                db.execute(
                    "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                    (seq,),
                )
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _drain_settlements(db, db_path, endpoint, deadline):
    """Deliver unconfirmed settlements in seq order while holding sender lock.

    Returns True only when no unconfirmed settlements remain.
    Returns False if another sender is active, delivery failed or is uncertain,
    or the invocation budget expired.
    """
    lock_path = os.path.realpath(db_path) + ".lock"
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    locked = False
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except BlockingIOError:
            return False

        while True:
            row = db.execute(
                "SELECT s.seq, b.id "
                "FROM settlements s "
                "JOIN batches b ON b.seq = s.seq "
                "WHERE s.confirmed = 0 "
                "ORDER BY s.seq ASC "
                "LIMIT 1"
            ).fetchone()
            if row is None:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                locked = False
                # Re-check after unlocking so a concurrent apply that committed
                # before unlock and saw the lock busy does not strand its row.
                pending = db.execute(
                    "SELECT 1 FROM settlements WHERE confirmed = 0 LIMIT 1"
                ).fetchone()
                if pending is not None:
                    try:
                        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        locked = True
                        continue
                    except BlockingIOError:
                        return False
                return True

            seq, key = row
            changes = db.execute(
                "SELECT meter, day, band, delta "
                "FROM adjustments "
                "WHERE id = ? "
                "ORDER BY meter ASC, day ASC, band ASC",
                (key,),
            ).fetchall()
            changes.sort(key=lambda r: (r[0], r[1], r[2]))

            if not changes:
                return False

            try:
                status = _put_with_budget(endpoint, key, changes, deadline)
            except Exception:
                return False

            if status != 200:
                return False

            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    "UPDATE settlements SET confirmed = 1 WHERE seq = ?",
                    (seq,),
                )
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
    finally:
        if locked:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
        os.close(lock_fd)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) < 3:
        return 1
    mode, path, endpoint, *files = args
    deadline = START_TIME + DEADLINE_SECONDS

    if mode == "apply":
        if len(files) != 1:
            return 1
        try:
            with open(files[0], encoding="utf-8") as source:
                update = json.load(source)
        except Exception:
            return 1

        db = sqlite3.connect(path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
        try:
            try:
                _post_update(db, update)
            except Exception:
                return 1
            try:
                _drain_settlements(db, path, endpoint, deadline)
            except Exception:
                pass
            return 0
        finally:
            db.close()

    if mode == "deliver":
        if files:
            return 1
        db = sqlite3.connect(path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
        try:
            try:
                return 0 if _drain_settlements(db, path, endpoint, deadline) else 1
            except Exception:
                return 1
        finally:
            db.close()

    return 1


if __name__ == "__main__":
    sys.exit(main())
