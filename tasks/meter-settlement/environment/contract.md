# Billing interface

Use Python 3.13 standard library. The operator initializes a local SQLite database from schema.sql. Each invocation runs in a fresh process. Paths are absolute and stable per ledger. The ledger directory is writable. A sibling lock file is allowed. Do not rely on any other persistent files, modify the schema or remove triggers. Only close.py is submitted. The supplied modules are available unchanged.

* python close.py apply DB SOCKET UPDATE
* python close.py deliver DB SOCKET

UPDATE is a UTF-8 JSON object like update.json. The id matches [A-Za-z0-9_-]+. Numbers are integers, never booleans or floats. Objects compare without regard to key order. Array order matters. Readings and resets accumulate across receipts. Duplicate resets count once. Current schedules and controls replace prior ones for the entire history. Missing controls clears them. See meter.md for the calculation. Its legacy file-output description has no bearing on this CLI.

ledger.post(connection, update) performs the required billing changes using the caller's transaction. It returns True for a new receipt, False for a matching retry and raises on conflict or invalid input. batches.seq records acceptance order. bills holds nonzero totals. adjustments contains signed differences per changed key, preserving history. Each receipt with adjustments must have exactly one settlements row at its seq, confirmed=0 until acknowledged and 1 thereafter. Never remove these rows. Receipts without adjustments have none. Initial ledgers satisfy these invariants.

gateway.put(socket_path, id, body) performs HTTP PUT /settlements/<id> on the supplied Unix socket. Body is the JSON array of [meter,day,band,delta] rows sorted by the first three fields for this receipt. Same key and equal JSON body returns 200 without a second effect. Different bodies for a stored key return 409. Distinct keys count separately. Only 200 acknowledges. Other statuses, exceptions and missing replies leave delivery uncertain. A gateway can hold requests for up to six seconds. During development on Windows the supplied helper also accepts tcp:PORT for a local simulator.

At most 100 receipts and 500 readings per ledger. Each invocation has 12 seconds total including waits. With an earlier reply paused, another valid apply must commit within three seconds. Concurrent applies need only attempt delivery if no sender is active. A later uncontended command must drain in order when healthy. Stop on an unconfirmed head. A busy or unsuccessful deliver exits nonzero, a drained one exits zero. The verifier uses at most one long pause per scenario. No background processes.

## Operator guarantees and recovery

Commands have the arity shown above. Each update supplies id, readings, resets and nonempty schedules (offsets and bands). Input shape, integer types, IDs and schedule coverage are guaranteed. The worker must reject semantic errors described in meter.md and conflicts with stored receipts. JSON whitespace is irrelevant. A rejected apply must leave posting rows unchanged and must not send its rejected payload. SQLite journals and a sibling lock file are allowed.

Use the receipt id as the settlement key. An unanswered request, a missing socket and every status other than 200 (even another 2xx) leave the head pending. Do not attempt later receipts while that head is unresolved. Recovery assumes the service eventually accepts the original body. An uncontended deliver with no work succeeds. A caller that cannot complete delivery because another sender is active or because its budget expired returns nonzero for deliver. The apply exit status still reflects posting.

The three-second posting window starts at the second worker invocation. The 12-second budget includes interpreter startup and waiting. The paused-reply case uses a small correction, never the legacy long-gap stress case. Output text is not graded.
