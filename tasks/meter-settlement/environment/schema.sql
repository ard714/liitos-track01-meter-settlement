CREATE TABLE batches(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
CREATE TABLE bills(meter TEXT, day TEXT, band TEXT, wh INTEGER NOT NULL, PRIMARY KEY(meter,day,band));
CREATE TABLE adjustments(id TEXT, meter TEXT, day TEXT, band TEXT, delta INTEGER NOT NULL, PRIMARY KEY(id,meter,day,band));

CREATE TABLE settlements(seq INTEGER PRIMARY KEY REFERENCES batches(seq), confirmed INTEGER NOT NULL DEFAULT 0 CHECK(confirmed IN (0,1)));

CREATE TABLE imports(through_seq INTEGER PRIMARY KEY, reconciled INTEGER NOT NULL DEFAULT 0 CHECK(reconciled IN (0,1)));
CREATE TABLE repairs(seq INTEGER REFERENCES batches(seq), meter TEXT, day TEXT, band TEXT, delta INTEGER NOT NULL CHECK(delta<>0), PRIMARY KEY(seq,meter,day,band));
CREATE TABLE repair_queue(seq INTEGER PRIMARY KEY REFERENCES batches(seq), confirmed INTEGER NOT NULL DEFAULT 0 CHECK(confirmed IN (0,1)));
