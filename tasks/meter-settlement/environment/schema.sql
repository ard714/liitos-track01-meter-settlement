CREATE TABLE batches(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL, payload TEXT NOT NULL);
CREATE TABLE bills(meter TEXT, day TEXT, band TEXT, wh INTEGER NOT NULL, PRIMARY KEY(meter,day,band));
CREATE TABLE adjustments(id TEXT, meter TEXT, day TEXT, band TEXT, delta INTEGER NOT NULL, PRIMARY KEY(id,meter,day,band));

CREATE TABLE settlements(seq INTEGER PRIMARY KEY REFERENCES batches(seq), confirmed INTEGER NOT NULL DEFAULT 0 CHECK(confirmed IN (0,1)));
