import json
from meter import close

def post(db, update):
    """Caller owns the transaction. Return True for a new receipt."""
    batch_id = update["id"]
    saved = db.execute("SELECT payload FROM batches WHERE id=?", (batch_id,)).fetchone()
    if saved:
        if json.loads(saved[0]) != update:
            raise ValueError("batch id reused")
        return False
    feed = {"readings": [], "resets": []}
    for (payload,) in db.execute("SELECT payload FROM batches"):
        previous = json.loads(payload)
        for field in feed:
            feed[field].extend(previous[field])
    for field in feed:
        feed[field].extend(update[field])
    for field in ("offsets", "bands", "controls"):
        if field in update:
            feed[field] = update[field]
    rows = close(feed)
    after = {(m, d, b): n for m, d, b, n in rows}
    before = {(m, d, b): n for m, d, b, n in db.execute("SELECT meter,day,band,wh FROM bills")}
    db.execute("INSERT INTO batches(id,payload) VALUES (?,?)",
               (batch_id, json.dumps(update)))
    db.execute("DELETE FROM bills")
    db.executemany("INSERT INTO bills(meter,day,band,wh) VALUES (?,?,?,?)", rows)
    for key in before.keys() | after.keys():
        delta = after.get(key, 0) - before.get(key, 0)
        if delta:
            db.execute("INSERT INTO adjustments(id,meter,day,band,delta) VALUES (?,?,?,?,?)",
                       (batch_id, *key, delta))
    return True
