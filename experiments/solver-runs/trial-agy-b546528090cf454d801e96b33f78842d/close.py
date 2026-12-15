"""CLI worker for billing ledger reconciliation, posting, and settlement delivery."""

import fcntl
import json
import os
import sqlite3
import sys
import time

from gateway import put
from ledger import post
from meter import close as meter_close

TOTAL_BUDGET_SECONDS = 12.0
DELIVERY_DEADLINE_MARGIN = 1.5
FIRST_ATTEMPT_MARGIN = 0.5
SQLITE_TIMEOUT_SECONDS = 10.0


def open_db(db_path):
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    db = sqlite3.connect(db_path, timeout=SQLITE_TIMEOUT_SECONDS, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    db.execute(f"PRAGMA busy_timeout = {int(SQLITE_TIMEOUT_SECONDS * 1000)}")
    return db


def run_in_write_tx(db, fn):
    db.execute("BEGIN IMMEDIATE")
    try:
        result = fn()
        db.execute("COMMIT")
        return result
    except BaseException:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def reconcile_imports(db):
    """Reconcile an imported legacy ledger within the caller's write transaction."""
    row = db.execute("SELECT through_seq, reconciled FROM imports").fetchone()
    if row is None or row[1] == 1:
        return
    through_seq, _ = row
    batches = db.execute(
        "SELECT seq, id, payload FROM batches WHERE seq <= ? ORDER BY seq ASC",
        (through_seq,),
    ).fetchall()

    readings = []
    resets = []
    prev_bills = {}
    last_rows = []

    for seq, batch_id, payload_json in batches:
        payload = json.loads(payload_json)
        readings.extend(payload["readings"])
        resets.extend(payload["resets"])
        feed = {"readings": readings, "resets": resets}
        for field in ("offsets", "bands", "controls"):
            if field in payload:
                feed[field] = payload[field]

        rows = meter_close(feed)
        curr_bills = {(m, d, b): wh for m, d, b, wh in rows}

        orig = {
            (m, d, b): delta
            for m, d, b, delta in db.execute(
                "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                (batch_id,),
            )
        }

        repair_rows = []
        for key in prev_bills.keys() | curr_bills.keys() | orig.keys():
            correct_delta = curr_bills.get(key, 0) - prev_bills.get(key, 0)
            repair_delta = correct_delta - orig.get(key, 0)
            if repair_delta:
                repair_rows.append((seq, *key, repair_delta))

        if repair_rows:
            db.executemany(
                "INSERT INTO repairs(seq, meter, day, band, delta) VALUES (?,?,?,?,?)",
                repair_rows,
            )
            db.execute(
                "INSERT INTO repair_queue(seq, confirmed) VALUES (?, 0)",
                (seq,),
            )

        prev_bills = curr_bills
        last_rows = rows

    db.execute("DELETE FROM bills")
    if last_rows:
        db.executemany(
            "INSERT INTO bills(meter, day, band, wh) VALUES (?,?,?,?)",
            last_rows,
        )
    db.execute("UPDATE imports SET reconciled=1 WHERE through_seq=?", (through_seq,))


def _fetch_sorted_changes(db, sql, param):
    rows = db.execute(sql, (param,)).fetchall()
    changes = [[m, d, b, delta] for m, d, b, delta in rows]
    changes.sort(key=lambda r: (r[0], r[1], r[2]))
    return changes


def next_pending_item(db):
    """Return (table, seq, key, changes) for the next unconfirmed item, or None."""
    db.execute("BEGIN")
    try:
        imp = db.execute("SELECT through_seq FROM imports").fetchone()
        if imp is None:
            row = db.execute(
                "SELECT s.seq, b.id FROM settlements s "
                "JOIN batches b ON s.seq = b.seq "
                "WHERE s.confirmed = 0 ORDER BY s.seq ASC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            seq, batch_id = row
            changes = _fetch_sorted_changes(
                db,
                "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                batch_id,
            )
            return ("settlements", seq, batch_id, changes)

        through_seq = imp[0]
        row = db.execute(
            "SELECT s.seq, b.id FROM settlements s "
            "JOIN batches b ON s.seq = b.seq "
            "WHERE s.confirmed = 0 AND s.seq <= ? ORDER BY s.seq ASC LIMIT 1",
            (through_seq,),
        ).fetchone()
        if row is not None:
            seq, batch_id = row
            changes = _fetch_sorted_changes(
                db,
                "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                batch_id,
            )
            return ("settlements", seq, batch_id, changes)

        row = db.execute(
            "SELECT r.seq, b.id FROM repair_queue r "
            "JOIN batches b ON r.seq = b.seq "
            "WHERE r.confirmed = 0 ORDER BY r.seq ASC LIMIT 1"
        ).fetchone()
        if row is not None:
            seq, batch_id = row
            changes = _fetch_sorted_changes(
                db,
                "SELECT meter, day, band, delta FROM repairs WHERE seq=?",
                seq,
            )
            return ("repair_queue", seq, f"fix:{batch_id}", changes)

        row = db.execute(
            "SELECT s.seq, b.id FROM settlements s "
            "JOIN batches b ON s.seq = b.seq "
            "WHERE s.confirmed = 0 AND s.seq > ? ORDER BY s.seq ASC LIMIT 1",
            (through_seq,),
        ).fetchone()
        if row is not None:
            seq, batch_id = row
            changes = _fetch_sorted_changes(
                db,
                "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                batch_id,
            )
            return ("settlements", seq, batch_id, changes)

        return None
    finally:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass


def try_acquire_sender_lock(db_path):
    lock_path = f"{os.path.abspath(db_path)}.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return fd


def deliver_pending(db, db_path, endpoint, start_time):
    """Attempt to drain pending settlements/repairs in order. Return True if drained."""
    lock_fd = try_acquire_sender_lock(db_path)
    if lock_fd is None:
        return False
    deadline = start_time + TOTAL_BUDGET_SECONDS - DELIVERY_DEADLINE_MARGIN
    first_deadline = start_time + TOTAL_BUDGET_SECONDS - FIRST_ATTEMPT_MARGIN
    attempts = 0
    try:
        while True:
            item = next_pending_item(db)
            if item is None:
                return True
            limit = first_deadline if attempts == 0 else deadline
            if time.monotonic() >= limit:
                return False
            attempts += 1
            table, seq, key, changes = item
            try:
                status = put(endpoint, key, changes)
            except Exception:
                return False
            if status != 200:
                return False

            def mark_confirmed():
                db.execute(f"UPDATE {table} SET confirmed=1 WHERE seq=?", (seq,))

            run_in_write_tx(db, mark_confirmed)
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(lock_fd)


def cmd_apply(db_path, endpoint, update_path, start_time):
    with open(update_path, encoding="utf-8") as source:
        update = json.load(source)

    db = open_db(db_path)
    try:
        def apply_tx():
            reconcile_imports(db)
            fresh = post(db, update)
            if fresh:
                batch_id = update["id"]
                has_adj = (
                    db.execute(
                        "SELECT 1 FROM adjustments WHERE id=? LIMIT 1",
                        (batch_id,),
                    ).fetchone()
                    is not None
                )
                if has_adj:
                    seq = db.execute(
                        "SELECT seq FROM batches WHERE id=?",
                        (batch_id,),
                    ).fetchone()[0]
                    db.execute(
                        "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                        (seq,),
                    )

        run_in_write_tx(db, apply_tx)

        try:
            deliver_pending(db, db_path, endpoint, start_time)
        except Exception:
            pass
        return 0
    finally:
        db.close()


def cmd_deliver(db_path, endpoint, start_time):
    db = open_db(db_path)
    try:
        imp = db.execute("SELECT reconciled FROM imports").fetchone()
        if imp is not None and imp[0] == 0:
            run_in_write_tx(db, lambda: reconcile_imports(db))

        drained = deliver_pending(db, db_path, endpoint, start_time)
        return 0 if drained else 1
    finally:
        db.close()


def main(argv):
    start_time = time.monotonic()
    if len(argv) < 1:
        return 1
    mode = argv[0]
    try:
        if mode == "apply" and len(argv) == 4:
            return cmd_apply(argv[1], argv[2], argv[3], start_time)
        if mode == "deliver" and len(argv) == 3:
            return cmd_deliver(argv[1], argv[2], start_time)
    except Exception:
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
