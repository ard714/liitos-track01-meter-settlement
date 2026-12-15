"""CLI worker for posting meter updates and delivering settlements."""

from contextlib import contextmanager
import errno
import fcntl
import json
import os
import sqlite3
import sys
import time

from gateway import put
from ledger import post

BUDGET_SECONDS = 10.0
MIN_DB_TIMEOUT = 0.5


def open_db(db_path: str, timeout: float) -> sqlite3.Connection:
    """Open SQLite connection with explicit transaction control."""
    return sqlite3.connect(
        db_path,
        timeout=max(MIN_DB_TIMEOUT, timeout),
        isolation_level=None,
    )


def rollback_quietly(db: sqlite3.Connection) -> None:
    """Roll back an active transaction without masking the original error."""
    if db.in_transaction:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass


@contextmanager
def try_sender_lock(db_path: str):
    """Attempt a non-blocking exclusive advisory lock on a sibling lock file."""
    lock_path = f"{db_path}.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    locked = False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            locked = True
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK):
                raise
        yield locked
    finally:
        if locked:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        os.close(fd)


def apply_update(db_path: str, update: dict, deadline: float) -> None:
    """Post a receipt update and record its settlement state atomically."""
    db = open_db(db_path, deadline - time.monotonic())
    try:
        db.execute("BEGIN IMMEDIATE")
        fresh = post(db, update)
        if fresh:
            batch_id = update["id"]
            has_adj = db.execute(
                "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                (batch_id,),
            ).fetchall()
            if has_adj:
                seq_rows = db.execute(
                    "SELECT seq FROM batches WHERE id = ?",
                    (batch_id,),
                ).fetchall()
                db.execute(
                    "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                    (seq_rows[0][0],),
                )
        db.execute("COMMIT")
    except Exception:
        rollback_quietly(db)
        raise
    finally:
        db.close()


def next_pending(db_path: str, deadline: float):
    """Fetch the oldest unconfirmed settlement and its sorted adjustment rows."""
    db = open_db(db_path, deadline - time.monotonic())
    try:
        rows = db.execute(
            "SELECT s.seq, b.id "
            "FROM settlements s "
            "JOIN batches b ON b.seq = s.seq "
            "WHERE s.confirmed = 0 "
            "ORDER BY s.seq ASC LIMIT 1"
        ).fetchall()
        if not rows:
            return None
        seq, batch_id = rows[0]
        changes = [
            list(row)
            for row in db.execute(
                "SELECT meter, day, band, delta "
                "FROM adjustments "
                "WHERE id = ? "
                "ORDER BY meter ASC, day ASC, band ASC",
                (batch_id,),
            ).fetchall()
        ]
        changes.sort(key=lambda row: (row[0], row[1], row[2]))
        return seq, batch_id, changes
    finally:
        db.close()


def mark_confirmed(db_path: str, seq: int, deadline: float) -> None:
    """Mark a delivered settlement row as confirmed."""
    db = open_db(db_path, deadline - time.monotonic())
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("UPDATE settlements SET confirmed = 1 WHERE seq = ?", (seq,))
        db.execute("COMMIT")
    except Exception:
        rollback_quietly(db)
        raise
    finally:
        db.close()


def deliver_pending(db_path: str, endpoint: str, deadline: float) -> bool:
    """Drain unconfirmed settlements in commit order while holding the sender lock."""
    try:
        with try_sender_lock(db_path) as locked:
            if not locked:
                return False
            while True:
                try:
                    item = next_pending(db_path, deadline)
                except sqlite3.Error:
                    return False
                if item is None:
                    return True
                if time.monotonic() >= deadline:
                    return False
                seq, batch_id, changes = item
                try:
                    status = put(endpoint, batch_id, changes)
                except Exception:
                    return False
                if status != 200:
                    return False
                try:
                    mark_confirmed(db_path, seq, deadline)
                except sqlite3.Error:
                    return False
    except OSError:
        return False


def main(argv: list[str]) -> int:
    deadline = time.monotonic() + BUDGET_SECONDS
    if len(argv) < 4:
        return 1
    mode, db_path, endpoint, *rest = argv[1:]
    if mode == "apply":
        if len(rest) != 1:
            return 1
        try:
            with open(rest[0], "r", encoding="utf-8") as source:
                update = json.load(source)
            apply_update(db_path, update, deadline)
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 1
        deliver_pending(db_path, endpoint, deadline)
        return 0
    if mode == "deliver":
        if rest:
            return 1
        return 0 if deliver_pending(db_path, endpoint, deadline) else 1
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
