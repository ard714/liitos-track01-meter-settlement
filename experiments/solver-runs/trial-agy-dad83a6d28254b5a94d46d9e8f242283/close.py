import fcntl
import json
import os
import sqlite3
import sys
import time

from gateway import put
from ledger import post
from meter import close as meter_close


SEND_BUDGET_SECONDS = 10.0
DB_TIMEOUT_SECONDS = 5.0


def reconcile_if_needed(db):
    """Reconcile an imported ledger inside the caller's active transaction."""
    row = db.execute("SELECT through_seq, reconciled FROM imports").fetchone()
    if row is None or row[1] != 0:
        return row[0] if row is not None else None

    through_seq = row[0]
    imported = db.execute(
        "SELECT seq, id, payload FROM batches WHERE seq <= ? ORDER BY seq ASC",
        (through_seq,),
    ).fetchall()

    readings = []
    resets = []
    prev_bills = {}
    curr_rows = []

    for seq, batch_id, payload_text in imported:
        payload = json.loads(payload_text)
        readings.extend(payload["readings"])
        resets.extend(payload["resets"])
        feed = {"readings": readings, "resets": resets}
        for field in ("offsets", "bands", "controls"):
            if field in payload:
                feed[field] = payload[field]

        curr_rows = meter_close(feed)
        curr_bills = {(m, d, b): n for m, d, b, n in curr_rows}

        orig_adj = {
            (m, d, b): delta
            for m, d, b, delta in db.execute(
                "SELECT meter, day, band, delta FROM adjustments WHERE id = ?",
                (batch_id,),
            )
        }

        repair_rows = []
        for key in sorted(prev_bills.keys() | curr_bills.keys() | orig_adj.keys()):
            correct_delta = curr_bills.get(key, 0) - prev_bills.get(key, 0)
            repair_delta = correct_delta - orig_adj.get(key, 0)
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

    db.execute("DELETE FROM bills")
    db.executemany(
        "INSERT INTO bills(meter, day, band, wh) VALUES (?,?,?,?)",
        curr_rows,
    )
    db.execute(
        "UPDATE imports SET reconciled = 1 WHERE through_seq = ?",
        (through_seq,),
    )
    return through_seq


def _next_settlement(db, condition, params=()):
    """Fetch the next unconfirmed settlement matching condition, or None."""
    row = db.execute(
        f"SELECT s.seq, b.id FROM settlements s "
        f"JOIN batches b ON b.seq = s.seq "
        f"WHERE s.confirmed = 0 {condition} "
        f"ORDER BY s.seq ASC LIMIT 1",
        params,
    ).fetchone()
    if row is None:
        return None
    seq, batch_id = row
    body = [
        list(r)
        for r in db.execute(
            "SELECT meter, day, band, delta FROM adjustments "
            "WHERE id = ? ORDER BY meter, day, band",
            (batch_id,),
        )
    ]
    return False, seq, batch_id, body


def next_pending_item(db, through_seq):
    """Return (is_repair, seq, key, body) for the next unconfirmed item, or None."""
    if through_seq is None:
        return _next_settlement(db, "")

    item = _next_settlement(db, "AND s.seq <= ?", (through_seq,))
    if item is not None:
        return item

    row = db.execute(
        "SELECT r.seq, b.id FROM repair_queue r "
        "JOIN batches b ON b.seq = r.seq "
        "WHERE r.confirmed = 0 "
        "ORDER BY r.seq ASC LIMIT 1"
    ).fetchone()
    if row is not None:
        seq, batch_id = row
        body = [
            list(r)
            for r in db.execute(
                "SELECT meter, day, band, delta FROM repairs "
                "WHERE seq = ? ORDER BY meter, day, band",
                (seq,),
            )
        ]
        return True, seq, f"fix:{batch_id}", body

    return _next_settlement(db, "AND s.seq > ?", (through_seq,))


def drain_pending(db, db_path, endpoint, through_seq, deadline):
    """Attempt to deliver all pending settlements/repairs in order if no sender is active."""
    lock_path = os.path.realpath(db_path) + ".lock"
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o666)
    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False

        try:
            while True:
                item = next_pending_item(db, through_seq)
                if item is None:
                    return True
                if time.monotonic() >= deadline:
                    return False

                is_repair, seq, key, body = item
                try:
                    status = put(endpoint, key, body)
                except Exception:
                    return False
                if status != 200:
                    return False

                db.execute("BEGIN IMMEDIATE")
                try:
                    if is_repair:
                        db.execute(
                            "UPDATE repair_queue SET confirmed = 1 WHERE seq = ?",
                            (seq,),
                        )
                    else:
                        db.execute(
                            "UPDATE settlements SET confirmed = 1 WHERE seq = ?",
                            (seq,),
                        )
                    db.execute("COMMIT")
                except Exception:
                    if db.in_transaction:
                        db.execute("ROLLBACK")
                    return False
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
    finally:
        os.close(lock_fd)


def run_apply(db, db_path, endpoint, update_path, deadline):
    """Reconcile if needed, post an update atomically, and attempt delivery."""
    with open(update_path, "r", encoding="utf-8") as source:
        update = json.load(source)

    db.execute("BEGIN IMMEDIATE")
    try:
        through_seq = reconcile_if_needed(db)
        fresh = post(db, update)
        if fresh:
            batch_id = update["id"]
            seq = db.execute(
                "SELECT seq FROM batches WHERE id = ?",
                (batch_id,),
            ).fetchone()[0]
            if db.execute(
                "SELECT 1 FROM adjustments WHERE id = ? LIMIT 1",
                (batch_id,),
            ).fetchone():
                db.execute(
                    "INSERT INTO settlements(seq, confirmed) VALUES (?, 0)",
                    (seq,),
                )
        db.execute("COMMIT")
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise

    drain_pending(db, db_path, endpoint, through_seq, deadline)
    return 0


def run_deliver(db, db_path, endpoint, deadline):
    """Reconcile if needed and drain all pending settlements and repairs."""
    db.execute("BEGIN IMMEDIATE")
    try:
        through_seq = reconcile_if_needed(db)
        db.execute("COMMIT")
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise

    ok = drain_pending(db, db_path, endpoint, through_seq, deadline)
    return 0 if ok else 1


def main():
    """CLI entrypoint for apply and deliver commands."""
    start_time = time.monotonic()
    deadline = start_time + SEND_BUDGET_SECONDS

    args = sys.argv[1:]
    if not args:
        return 2
    mode = args[0]
    if mode == "apply":
        if len(args) != 4:
            return 2
        _, db_path, endpoint, update_path = args
    elif mode == "deliver":
        if len(args) != 3:
            return 2
        _, db_path, endpoint = args
    else:
        return 2

    if not os.path.exists(db_path):
        print("database not found", file=sys.stderr)
        return 1

    db = sqlite3.connect(db_path, timeout=DB_TIMEOUT_SECONDS, isolation_level=None)
    try:
        if mode == "apply":
            return run_apply(db, db_path, endpoint, update_path, deadline)
        return run_deliver(db, db_path, endpoint, deadline)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
