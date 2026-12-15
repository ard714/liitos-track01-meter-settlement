import json
import sqlite3
import sys
from ledger import post
from gateway import put

mode, path, endpoint, *files = sys.argv[1:]
db = sqlite3.connect(path)
if mode == "apply":
    with open(files[0]) as source:
        update = json.load(source)
    with db:
        db.execute("BEGIN IMMEDIATE")
        fresh = post(db, update)
    if fresh:
        key = update["id"]
        changes = list(db.execute("SELECT meter,day,band,delta FROM adjustments WHERE id=?", (key,)))
        if changes:
            put(endpoint, key, changes)
db.close()
