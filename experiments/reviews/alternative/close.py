import fcntl
import json
import os
import sqlite3
import sys
import time

from gateway import put
from ledger import post
from meter import close as close_meter


def connect_db(db_path):
    db = sqlite3.connect(db_path, timeout=5.0, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    return db


def reconcile_if_needed(db):
    row = db.execute("SELECT through_seq, reconciled FROM imports").fetchone()
    if row is None or row[1] == 1:
        return
    through_seq = row[0]

    batches = db.execute(
        "SELECT seq, id, payload FROM batches WHERE seq <= ? ORDER BY seq ASC",
        (through_seq,),
    ).fetchall()

    readings = []
    resets = []
    prev_bills = {}

    for seq, batch_id, payload_str in batches:
        update = json.loads(payload_str)
        readings.extend(update["readings"])
        resets.extend(update["resets"])
        feed = {
            "readings": readings,
            "resets": resets,
            "offsets": update["offsets"],
            "bands": update["bands"],
        }
        if "controls" in update:
            feed["controls"] = update["controls"]

        rows = close_meter(feed)
        curr_bills = {(m, d, b): wh for m, d, b, wh in rows}

        orig = {
            (m, d, b): delta
            for m, d, b, delta in db.execute(
                "SELECT meter, day, band, delta FROM adjustments WHERE id = ?",
                (batch_id,),
            )
        }

        has_repair = False
        all_keys = prev_bills.keys() | curr_bills.keys() | orig.keys()
        for key in all_keys:
            correct_delta = curr_bills.get(key, 0) - prev_bills.get(key, 0)
            repair_delta = correct_delta - orig.get(key, 0)
            if repair_delta != 0:
                db.execute(
                    "INSERT INTO repairs(seq, meter, day, band, delta) VALUES (?, ?, ?, ?, ?)",
                    (seq, *key, repair_delta),
                )
                has_repair = True

        if has_repair:
            db.execute(
                "INSERT INTO repair_queue(seq, confirmed) VALUES (?, 0)",
                (seq,),
            )

        prev_bills = curr_bills

    db.execute("DELETE FROM bills")
    if prev_bills:
        db.executemany(
            "INSERT INTO bills(meter, day, band, wh) VALUES (?, ?, ?, ?)",
            [(*key, wh) for key, wh in prev_bills.items()],
        )
    db.execute(
        "UPDATE imports SET reconciled = 1 WHERE through_seq = ?",
        (through_seq,),
    )


def apply_update(db, update):
    db.execute("BEGIN IMMEDIATE")
    try:
        reconcile_if_needed(db)
        fresh = post(db, update)
        if fresh:
            batch_id = update["id"]
            has_adj = db.execute(
                "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                (batch_id,),
            ).fetchone()
            if has_adj:
                seq = db.execute(
                    "SELECT seq FROM batches WHERE id = ?",
                    (batch_id,),
                ).fetchone()[0]
                db.execute(
                    "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                    (seq,),
                )
        db.execute("COMMIT")
    except Exception:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def next_pending(db):
    imp = db.execute("SELECT through_seq FROM imports").fetchone()
    if imp is None:
        row = db.execute(
            "SELECT s.seq, b.id FROM settlements s "
            "JOIN batches b ON b.seq = s.seq "
            "WHERE s.confirmed = 0 ORDER BY s.seq ASC LIMIT 1"
        ).fetchone()
        if row:
            seq, batch_id = row
            changes = db.execute(
                "SELECT meter, day, band, delta FROM adjustments "
                "WHERE id = ? ORDER BY meter ASC, day ASC, band ASC",
                (batch_id,),
            ).fetchall()
            return ("settlements", seq, batch_id, changes)
        return None

    through_seq = imp[0]

    row = db.execute(
        "SELECT s.seq, b.id FROM settlements s "
        "JOIN batches b ON b.seq = s.seq "
        "WHERE s.confirmed = 0 AND s.seq <= ? ORDER BY s.seq ASC LIMIT 1",
        (through_seq,),
    ).fetchone()
    if row:
        seq, batch_id = row
        changes = db.execute(
            "SELECT meter, day, band, delta FROM adjustments "
            "WHERE id = ? ORDER BY meter ASC, day ASC, band ASC",
            (batch_id,),
        ).fetchall()
        return ("settlements", seq, batch_id, changes)

    row = db.execute(
        "SELECT rq.seq, b.id FROM repair_queue rq "
        "JOIN batches b ON b.seq = rq.seq "
        "WHERE rq.confirmed = 0 ORDER BY rq.seq ASC LIMIT 1"
    ).fetchone()
    if row:
        seq, batch_id = row
        changes = db.execute(
            "SELECT meter, day, band, delta FROM repairs "
            "WHERE seq = ? ORDER BY meter ASC, day ASC, band ASC",
            (seq,),
        ).fetchall()
        return ("repair_queue", seq, f"fix:{batch_id}", changes)

    row = db.execute(
        "SELECT s.seq, b.id FROM settlements s "
        "JOIN batches b ON b.seq = s.seq "
        "WHERE s.confirmed = 0 AND s.seq > ? ORDER BY s.seq ASC LIMIT 1",
        (through_seq,),
    ).fetchone()
    if row:
        seq, batch_id = row
        changes = db.execute(
            "SELECT meter, day, band, delta FROM adjustments "
            "WHERE id = ? ORDER BY meter ASC, day ASC, band ASC",
            (batch_id,),
        ).fetchall()
        return ("settlements", seq, batch_id, changes)

    return None


def confirm_pending(db, table, seq):
    db.execute("BEGIN IMMEDIATE")
    try:
        if table == "settlements":
            db.execute("UPDATE settlements SET confirmed = 1 WHERE seq = ?", (seq,))
        else:
            db.execute("UPDATE repair_queue SET confirmed = 1 WHERE seq = ?", (seq,))
        db.execute("COMMIT")
    except Exception:
        try:
            db.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise


def deliver_pending(db, db_path, endpoint, deadline):
    lock_path = f"{db_path}.deliver.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False

        while True:
            db.execute("BEGIN")
            try:
                item = next_pending(db)
            finally:
                db.execute("COMMIT")

            if item is None:
                return True

            if time.monotonic() >= deadline:
                return False

            table, seq, key, changes = item
            try:
                status = put(endpoint, key, changes)
            except Exception:
                return False

            if status != 200:
                return False

            confirm_pending(db, table, seq)
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(fd)


def main():
    start = time.monotonic()
    deadline = start + 10.5

    if len(sys.argv) < 4:
        sys.exit(1)

    mode, db_path, endpoint, *files = sys.argv[1:]
    if mode == "apply":
        if len(files) != 1:
            sys.exit(1)
        try:
            with open(files[0], encoding="utf-8") as source:
                update = json.load(source)
        except Exception:
            sys.exit(1)

        db = connect_db(db_path)
        try:
            try:
                apply_update(db, update)
            except Exception:
                sys.exit(1)
            deliver_pending(db, db_path, endpoint, deadline)
        finally:
            db.close()
    elif mode == "deliver":
        if files:
            sys.exit(1)
        db = connect_db(db_path)
        try:
            db.execute("BEGIN IMMEDIATE")
            try:
                reconcile_if_needed(db)
                db.execute("COMMIT")
            except Exception:
                try:
                    db.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                sys.exit(1)

            if not deliver_pending(db, db_path, endpoint, deadline):
                sys.exit(1)
        finally:
            db.close()
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
