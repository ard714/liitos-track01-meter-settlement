"""CLI worker for billing ledger reconciliation and settlement delivery."""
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
from meter import close

SOFT_BUDGET_SECONDS = 8.0
FIRST_ATTEMPT_BUDGET_SECONDS = 11.2
DB_TIMEOUT_SECONDS = 10.0


@contextmanager
def transaction(db):
    """Run an immediate SQLite transaction, rolling back on error."""
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    else:
        if db.in_transaction:
            db.execute("COMMIT")


def _sorted_rows(rows):
    return sorted((list(row) for row in rows), key=lambda r: (r[0], r[1], r[2]))


def reconcile_imports(db):
    """Reconcile an imported ledger once in place; return through_seq or None."""
    imp = db.execute("SELECT through_seq, reconciled FROM imports").fetchone()
    if imp is None:
        return None
    through_seq, reconciled = imp
    if reconciled:
        return through_seq

    imported = db.execute(
        "SELECT seq, id, payload FROM batches WHERE seq <= ? ORDER BY seq ASC",
        (through_seq,),
    ).fetchall()

    cum_readings = []
    cum_resets = []
    prev_bills = {}
    last_rows = []

    for seq, batch_id, payload_json in imported:
        payload = json.loads(payload_json)
        cum_readings.extend(payload["readings"])
        cum_resets.extend(payload["resets"])
        feed = {"readings": cum_readings, "resets": cum_resets}
        for field in ("offsets", "bands", "controls"):
            if field in payload:
                feed[field] = payload[field]

        last_rows = close(feed)
        curr_bills = {(m, d, b): n for m, d, b, n in last_rows}
        orig_adj = {
            (m, d, b): delta
            for m, d, b, delta in db.execute(
                "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                (batch_id,),
            )
        }

        repair_rows = []
        for key in prev_bills.keys() | curr_bills.keys() | orig_adj.keys():
            correct_delta = curr_bills.get(key, 0) - prev_bills.get(key, 0)
            repair_delta = correct_delta - orig_adj.get(key, 0)
            if repair_delta:
                repair_rows.append((seq, *key, repair_delta))

        if repair_rows:
            db.executemany(
                "INSERT INTO repairs(seq,meter,day,band,delta) VALUES (?,?,?,?,?)",
                repair_rows,
            )
            db.execute(
                "INSERT INTO repair_queue(seq,confirmed) VALUES (?,0)",
                (seq,),
            )
        prev_bills = curr_bills

    db.execute("DELETE FROM bills")
    if last_rows:
        db.executemany(
            "INSERT INTO bills(meter,day,band,wh) VALUES (?,?,?,?)",
            last_rows,
        )
    db.execute("UPDATE imports SET reconciled=1")
    return through_seq


def apply_update(db, update):
    """Reconcile if needed and post update; return through_seq or None."""
    through_seq = reconcile_imports(db)
    fresh = post(db, update)
    if fresh:
        batch_id = update["id"]
        has_adj = db.execute(
            "SELECT 1 FROM adjustments WHERE id=? LIMIT 1",
            (batch_id,),
        ).fetchone()
        if has_adj is not None:
            seq = db.execute(
                "SELECT seq FROM batches WHERE id=?",
                (batch_id,),
            ).fetchone()[0]
            db.execute(
                "INSERT INTO settlements(seq,confirmed) VALUES (?,0)",
                (seq,),
            )
    return through_seq


def _next_pending(db, through_seq):
    """Return (kind, seq, key, body) for the next unconfirmed item, or None."""
    if through_seq is not None:
        row = db.execute(
            "SELECT b.seq, b.id FROM settlements s "
            "JOIN batches b ON b.seq = s.seq "
            "WHERE s.confirmed = 0 AND s.seq <= ? "
            "ORDER BY b.seq ASC LIMIT 1",
            (through_seq,),
        ).fetchone()
        if row is not None:
            seq, batch_id = row
            body = _sorted_rows(
                db.execute(
                    "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                    (batch_id,),
                )
            )
            return ("settlement", seq, batch_id, body)

        row = db.execute(
            "SELECT b.seq, b.id FROM repair_queue r "
            "JOIN batches b ON b.seq = r.seq "
            "WHERE r.confirmed = 0 "
            "ORDER BY r.seq ASC LIMIT 1",
        ).fetchone()
        if row is not None:
            seq, batch_id = row
            body = _sorted_rows(
                db.execute(
                    "SELECT meter, day, band, delta FROM repairs WHERE seq=?",
                    (seq,),
                )
            )
            return ("repair", seq, f"fix:{batch_id}", body)

        row = db.execute(
            "SELECT b.seq, b.id FROM settlements s "
            "JOIN batches b ON b.seq = s.seq "
            "WHERE s.confirmed = 0 AND s.seq > ? "
            "ORDER BY b.seq ASC LIMIT 1",
            (through_seq,),
        ).fetchone()
    else:
        row = db.execute(
            "SELECT b.seq, b.id FROM settlements s "
            "JOIN batches b ON b.seq = s.seq "
            "WHERE s.confirmed = 0 "
            "ORDER BY b.seq ASC LIMIT 1",
        ).fetchone()

    if row is None:
        return None
    seq, batch_id = row
    body = _sorted_rows(
        db.execute(
            "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
            (batch_id,),
        )
    )
    return ("settlement", seq, batch_id, body)


def _acquire_sender_lock(lock_path):
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in (errno.EAGAIN, errno.EACCES):
            return None
        raise
    return fd


def _release_sender_lock(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def deliver_pending(db, db_path, endpoint, through_seq, start_time):
    """Drain unconfirmed settlements and repairs in order if no sender is active."""
    lock_fd = _acquire_sender_lock(f"{db_path}.lock")
    if lock_fd is None:
        return False

    attempts = 0
    try:
        while True:
            with transaction(db):
                item = _next_pending(db, through_seq)
                if item is None:
                    # Release sender lock inside the DB transaction so a concurrent
                    # apply cannot commit after this check and miss the lock handoff.
                    _release_sender_lock(lock_fd)
                    lock_fd = None
                    return True

            budget = SOFT_BUDGET_SECONDS if attempts else FIRST_ATTEMPT_BUDGET_SECONDS
            if time.monotonic() - start_time >= budget:
                return False

            kind, seq, key, body = item
            try:
                status = put(endpoint, key, body)
            except Exception:
                return False
            attempts += 1

            if status != 200:
                return False

            with transaction(db):
                if kind == "settlement":
                    db.execute("UPDATE settlements SET confirmed=1 WHERE seq=?", (seq,))
                else:
                    db.execute("UPDATE repair_queue SET confirmed=1 WHERE seq=?", (seq,))
    finally:
        if lock_fd is not None:
            _release_sender_lock(lock_fd)


def main(argv):
    start_time = time.monotonic()
    if len(argv) < 3:
        return 1
    mode, path, endpoint, *files = argv

    if mode == "apply":
        if len(files) != 1:
            return 1
        try:
            with open(files[0], encoding="utf-8") as source:
                update = json.load(source)
        except Exception:
            return 1
        if not isinstance(update, dict):
            return 1
    elif mode == "deliver":
        if files:
            return 1
        update = None
    else:
        return 1

    db = None
    try:
        db = sqlite3.connect(path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
        with transaction(db):
            if mode == "apply":
                through_seq = apply_update(db, update)
            else:
                through_seq = reconcile_imports(db)
    except Exception:
        if db is not None:
            db.close()
        return 1

    try:
        drained = deliver_pending(db, path, endpoint, through_seq, start_time)
    except Exception:
        return 1 if mode == "deliver" else 0
    finally:
        db.close()

    if mode == "apply":
        return 0
    return 0 if drained else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
