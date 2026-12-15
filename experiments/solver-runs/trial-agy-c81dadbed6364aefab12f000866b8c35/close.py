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

DELIVERY_BUDGET_SECONDS = 10.5
DB_TIMEOUT_SECONDS = 8.0


def get_import_state(db):
    """Return (through_seq, reconciled) or None for ordinary ledgers."""
    row = db.execute("SELECT through_seq, reconciled FROM imports").fetchone()
    if row is None:
        return None
    return row[0], bool(row[1])


def reconcile_imported(db):
    """Reconcile an imported ledger in-place within the caller's transaction."""
    state = get_import_state(db)
    if state is None:
        return None
    through_seq, reconciled = state
    if reconciled:
        return through_seq

    imported_batches = db.execute(
        "SELECT seq, id, payload FROM batches WHERE seq <= ? ORDER BY seq ASC",
        (through_seq,),
    ).fetchall()

    all_readings = []
    all_resets = []
    prev_bills = {}
    repair_rows = []
    repair_queue_rows = []
    curr_rows = []

    for seq, batch_id, payload_json in imported_batches:
        u = json.loads(payload_json)
        all_readings.extend(u["readings"])
        all_resets.extend(u["resets"])
        feed = {"readings": all_readings, "resets": all_resets}
        for field in ("offsets", "bands", "controls"):
            if field in u:
                feed[field] = u[field]
        curr_rows = close(feed)
        curr_bills = {(m, d, b): n for m, d, b, n in curr_rows}

        orig_adj = {
            (m, d, b): delta
            for m, d, b, delta in db.execute(
                "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                (batch_id,),
            )
        }

        has_repair = False
        for key in sorted(prev_bills.keys() | curr_bills.keys() | orig_adj.keys()):
            correct_delta = curr_bills.get(key, 0) - prev_bills.get(key, 0)
            repair_delta = correct_delta - orig_adj.get(key, 0)
            if repair_delta != 0:
                repair_rows.append((seq, *key, repair_delta))
                has_repair = True

        if has_repair:
            repair_queue_rows.append((seq, 0))

        prev_bills = curr_bills

    db.execute("DELETE FROM bills")
    if curr_rows:
        db.executemany(
            "INSERT INTO bills(meter,day,band,wh) VALUES (?,?,?,?)",
            curr_rows,
        )
    if repair_rows:
        db.executemany(
            "INSERT INTO repairs(seq,meter,day,band,delta) VALUES (?,?,?,?,?)",
            repair_rows,
        )
    if repair_queue_rows:
        db.executemany(
            "INSERT INTO repair_queue(seq,confirmed) VALUES (?,?)",
            repair_queue_rows,
        )
    db.execute("UPDATE imports SET reconciled=1 WHERE through_seq=?", (through_seq,))
    return through_seq


def _fetch_settlement(db, where_clause, params=()):
    row = db.execute(
        f"SELECT s.seq, b.id FROM settlements s "
        f"JOIN batches b ON b.seq = s.seq "
        f"WHERE {where_clause} ORDER BY s.seq ASC LIMIT 1",
        params,
    ).fetchone()
    if row is None:
        return None
    seq, batch_id = row
    changes = [
        list(r)
        for r in db.execute(
            "SELECT meter, day, band, delta FROM adjustments "
            "WHERE id=? ORDER BY meter ASC, day ASC, band ASC",
            (batch_id,),
        )
    ]
    return "settlement", seq, batch_id, changes


def _fetch_repair(db):
    row = db.execute(
        "SELECT rq.seq, b.id FROM repair_queue rq "
        "JOIN batches b ON b.seq = rq.seq "
        "WHERE rq.confirmed = 0 ORDER BY rq.seq ASC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    seq, batch_id = row
    changes = [
        list(r)
        for r in db.execute(
            "SELECT meter, day, band, delta FROM repairs "
            "WHERE seq=? ORDER BY meter ASC, day ASC, band ASC",
            (seq,),
        )
    ]
    return "repair", seq, f"fix:{batch_id}", changes


def next_pending(db, through_seq):
    """Return the next unconfirmed item in external settlement order, or None."""
    if through_seq is None:
        return _fetch_settlement(db, "s.confirmed = 0")

    item = _fetch_settlement(db, "s.confirmed = 0 AND s.seq <= ?", (through_seq,))
    if item is not None:
        return item

    item = _fetch_repair(db)
    if item is not None:
        return item

    return _fetch_settlement(db, "s.confirmed = 0 AND s.seq > ?", (through_seq,))


def try_acquire_sender_lock(db_path):
    """Acquire non-blocking exclusive flock on sibling lock file; return fd or None."""
    lock_path = os.path.abspath(db_path) + ".lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            return None
        raise
    return fd


def drain_pending(db, db_path, endpoint, through_seq, start_time):
    """Attempt to deliver all pending settlements/repairs in order. Return True if drained."""
    while True:
        fd = try_acquire_sender_lock(db_path)
        if fd is None:
            return False
        try:
            while True:
                item = next_pending(db, through_seq)
                if item is None:
                    break
                if time.monotonic() - start_time >= DELIVERY_BUDGET_SECONDS:
                    return False
                kind, seq, key, changes = item
                try:
                    status = put(endpoint, key, changes)
                except Exception:
                    return False
                if status != 200:
                    return False
                table = "settlements" if kind == "settlement" else "repair_queue"
                db.execute("BEGIN IMMEDIATE")
                try:
                    db.execute(f"UPDATE {table} SET confirmed=1 WHERE seq=?", (seq,))
                    db.execute("COMMIT")
                except Exception:
                    if db.in_transaction:
                        db.execute("ROLLBACK")
                    return False
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
        if next_pending(db, through_seq) is None:
            return True


def run_apply(db_path, endpoint, update_path, start_time):
    with open(update_path, "r", encoding="utf-8") as source:
        update = json.load(source)

    db = sqlite3.connect(db_path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            through_seq = reconcile_imported(db)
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
                        "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                        (seq,),
                    )
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise

        if next_pending(db, through_seq) is not None:
            drain_pending(db, db_path, endpoint, through_seq, start_time)
    finally:
        db.close()
    return 0


def run_deliver(db_path, endpoint, start_time):
    db = sqlite3.connect(db_path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
    try:
        state = get_import_state(db)
        if state is not None and not state[1]:
            db.execute("BEGIN IMMEDIATE")
            try:
                through_seq = reconcile_imported(db)
                db.execute("COMMIT")
            except Exception:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        else:
            through_seq = state[0] if state is not None else None

        if not drain_pending(db, db_path, endpoint, through_seq, start_time):
            return 1
        return 0
    finally:
        db.close()


def main():
    start_time = time.monotonic()
    args = sys.argv[1:]
    if not args:
        return 2
    mode = args[0]
    try:
        if mode == "apply" and len(args) == 4:
            _, db_path, endpoint, update_path = args
            return run_apply(db_path, endpoint, update_path, start_time)
        if mode == "deliver" and len(args) == 3:
            _, db_path, endpoint = args
            return run_deliver(db_path, endpoint, start_time)
        return 2
    except Exception as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
