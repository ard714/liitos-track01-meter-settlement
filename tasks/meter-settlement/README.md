# V4 verifier

Run from the task directory on a trusted Linux Docker host. Build with `docker build -t meter-settlement:v4 environment`. Grade an isolated copy using `REWARD_DIR="$(mktemp -d)" sh tests/test.sh solution/close.py` or replace the last argument with a regular submission file. Without REWARD_DIR the wrapper uses /logs/verifier/reward.txt. A full pass scores one. A complete failing report scores zero. Missing checks or a Docker launch failure require investigation. Local TCP development is for trusted fixtures only.

The agent receives only instruction.md and the /work contents of the Dockerfile image. Run solution/solve.sh from a read-only /solution mount in a disposable writable reference container to install the reference. The matrix grades its source file directly. Each scenario starts with a new native Linux temporary directory, SQLite file and Unix socket service. Only the submitted file, case state and service directory cross into network-disabled workers. The host observes the ledger, requests and effective payments. The Docker entrypoint signals readiness before the Python invocation. The paused tests use gateway events and polling of committed receipts.

| Case | Required observation |
|---|---|
| rollback | A rejected queue insertion has no local or external effect |
| crash | A lost response after a process kill is recoverable without a second payment |
| frozen | A 10 to 7 correction pays +10 and −3 |
| slow | An overlapping correction commits within three seconds without overtaking |
| ordering | A new apply recovers an older unpaid item first |
| replay | Key order is immaterial, array order matters and no change produces no payment |
| conflict | Neither 204 nor 409 acknowledges a payment |
| invalid | A failed reading leaves its ID available and an unavailable socket leaves work pending |
| tariffs | Controlled rounding produces sorted multi-meter settlement rows |
| attribution | Two offsetting repairs remain necessary even with a correct ending balance |
| residual | Partial payments and a tariff change require per-coordinate repairs before a new posting |
| cutover | A rejected new posting rolls back the entire reconciliation |
| recovery | A kill while a repair is accepted and a concurrent posting commits preserves both |
| contention | Two applies against an unreconciled ledger yield a serial outcome |

Control A sends before commit, B confirms before response, C reconstructs from current bills, D holds the ledger write lock during I/O, and E reverses delivery. F suppresses offsetting repairs, G disregards amounts already posted, H lets new receipts overtake repairs, and I commits the repair separately. QC requires each control to fail its specified scenario. No external service is used during grading.
