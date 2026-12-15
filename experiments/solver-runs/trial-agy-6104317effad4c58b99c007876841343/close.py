import fcntl
import http.client
import json
import os
import sqlite3
import sys
import time

from gateway import put
from ledger import post
from meter import close as meter_close


def reconcile_import(db):
    """Reconcile an imported ledger in-place within the caller's transaction."""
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
    for seq, batch_id, payload_str in batches:
        upd = json.loads(payload_str)
        readings.extend(upd["readings"])
        resets.extend(upd["resets"])
        feed = {"readings": readings, "resets": resets}
        for field in ("offsets", "bands", "controls"):
            if field in upd:
                feed[field] = upd[field]
        rows = meter_close(feed)
        last_rows = rows
        curr_bills = {(m, d, b): n for m, d, b, n in rows}
        correct = {}
        for key in prev_bills.keys() | curr_bills.keys():
            delta = curr_bills.get(key, 0) - prev_bills.get(key, 0)
            if delta:
                correct[key] = delta
        orig = {
            (m, d, b): delta
            for m, d, b, delta in db.execute(
                "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
                (batch_id,),
            )
        }
        repair_rows = []
        for key in correct.keys() | orig.keys():
            delta = correct.get(key, 0) - orig.get(key, 0)
            if delta:
                repair_rows.append((seq, *key, delta))
        if repair_rows:
            db.executemany(
                "INSERT INTO repairs(seq,meter,day,band,delta) VALUES (?,?,?,?,?)",
                repair_rows,
            )
            db.execute("INSERT INTO repair_queue(seq,confirmed) VALUES (?,0)", (seq,))
        prev_bills = curr_bills
    db.execute("DELETE FROM bills")
    db.executemany("INSERT INTO bills(meter,day,band,wh) VALUES (?,?,?,?)", last_rows)
    db.execute("UPDATE imports SET reconciled=1")


def apply_post(db_path, update):
    """Reconcile if needed and post update atomically."""
    db = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            reconcile_import(db)
            fresh = post(db, update)
            if fresh:
                batch_id = update["id"]
                has_adj = db.execute(
                    "SELECT 1 FROM adjustments WHERE id=? LIMIT 1", (batch_id,)
                ).fetchone()
                if has_adj:
                    seq = db.execute(
                        "SELECT seq FROM batches WHERE id=?", (batch_id,)
                    ).fetchone()[0]
                    db.execute(
                        "INSERT INTO settlements(seq,confirmed) VALUES (?,0)", (seq,)
                    )
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    finally:
        db.close()


def ensure_reconciled(db_path):
    """Ensure any pending import reconciliation is committed."""
    db = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    try:
        row = db.execute("SELECT reconciled FROM imports").fetchone()
        if row is None or row[0] == 1:
            return
        db.execute("BEGIN IMMEDIATE")
        try:
            reconcile_import(db)
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    finally:
        db.close()


def _sorted_rows(rows):
    return sorted(([m, d, b, n] for m, d, b, n in rows), key=lambda r: (r[0], r[1], r[2]))


def _next_settlement(db, where_clause, params=()):
    row = db.execute(
        f"SELECT s.seq, b.id FROM settlements s "
        f"JOIN batches b ON b.seq = s.seq "
        f"WHERE s.confirmed = 0 {where_clause} ORDER BY s.seq ASC LIMIT 1",
        params,
    ).fetchone()
    if row is None:
        return None
    seq, batch_id = row
    adj = db.execute(
        "SELECT meter, day, band, delta FROM adjustments WHERE id=?",
        (batch_id,),
    ).fetchall()
    return ("settlements", seq, batch_id, _sorted_rows(adj))


def next_pending_item(db_path):
    """Return the next unconfirmed settlement or repair in delivery order."""
    db = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    try:
        imp = db.execute("SELECT through_seq FROM imports").fetchone()
        if imp is None:
            return _next_settlement(db, "")

        through_seq = imp[0]
        item = _next_settlement(db, "AND s.seq <= ?", (through_seq,))
        if item is not None:
            return item

        row = db.execute(
            "SELECT rq.seq, b.id FROM repair_queue rq "
            "JOIN batches b ON b.seq = rq.seq "
            "WHERE rq.confirmed = 0 ORDER BY rq.seq ASC LIMIT 1"
        ).fetchone()
        if row is not None:
            seq, batch_id = row
            rep = db.execute(
                "SELECT meter, day, band, delta FROM repairs WHERE seq=?",
                (seq,),
            ).fetchall()
            return ("repair_queue", seq, f"fix:{batch_id}", _sorted_rows(rep))

        return _next_settlement(db, "AND s.seq > ?", (through_seq,))
    finally:
        db.close()


def mark_confirmed(db_path, table, seq):
    """Mark a delivered settlement or repair item confirmed."""
    db = sqlite3.connect(db_path, timeout=10.0, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        try:
            if table == "settlements":
                db.execute("UPDATE settlements SET confirmed=1 WHERE seq=?", (seq,))
            else:
                db.execute("UPDATE repair_queue SET confirmed=1 WHERE seq=?", (seq,))
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
    finally:
        db.close()


def deliver_pending(db_path, endpoint, start_time):
    """Drain pending deliveries in order if no other sender is active."""
    lock_path = f"{db_path}.lock"
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        try:
            sent_any = False
            while True:
                item = next_pending_item(db_path)
                if item is None:
                    return True
                elapsed = time.monotonic() - start_time
                if (sent_any and elapsed >= 10.0) or elapsed >= 11.5:
                    return False
                table, seq, key, changes = item
                status = put(endpoint, key, changes)
                if status != 200:
                    return False
                mark_confirmed(db_path, table, seq)
                sent_any = True
        except (OSError, http.client.HTTPException, ValueError, sqlite3.Error):
            return False
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        os.close(lock_fd)


def main():
    start_time = time.monotonic()
    args = sys.argv[1:]
    if not args:
        sys.exit(2)
    mode = args[0]
    if mode == "apply":
        if len(args) != 4:
            sys.exit(2)
        _, db_path, endpoint, update_path = args
        if not os.path.exists(db_path):
            sys.exit(1)
        try:
            with open(update_path, encoding="utf-8") as source:
                update = json.load(source)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            sys.exit(1)
        try:
            apply_post(db_path, update)
        except (sqlite3.Error, ValueError, KeyError, TypeError):
            sys.exit(1)
        deliver_pending(db_path, endpoint, start_time)
    elif mode == "deliver":
        if len(args) != 3:
            sys.exit(2)
        _, db_path, endpoint = args
        if not os.path.exists(db_path):
            sys.exit(1)
        try:
            ensure_reconciled(db_path)
        except (sqlite3.Error, ValueError, KeyError, TypeError):
            sys.exit(1)
        if not deliver_pending(db_path, endpoint, start_time):
            sys.exit(1)
    else:
        sys.exit(2)


if __name__ == "__main__":
    main()
