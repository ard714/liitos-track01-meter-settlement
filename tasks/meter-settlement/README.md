# Reproducing one trial

Use the trusted Linux host from this directory. Run `docker build -t meter-settlement:qc environment` and `sh tests/test.sh solution/close.py`. Replace the argument with a submitted file for a candidate. The host writes /logs/verifier/reward.txt or the specified REWARD_DIR. The wrapper starts at zero and writes one only on a clean pass. A failed launch or incomplete test log is an infrastructure error.

The grader starts fresh Docker workers with the submission mounted read-only at /work/close.py, network disabled, a disposable state directory and the gateway socket. Test sources and expected answers stay outside the workers. The local development switch bypasses Docker and uses TCP. Use it only with trusted source files. Temporary folders reset between scenarios. No test uses a production payment service.

The agent image contains the starter and public dependencies only. Run sh /solution/solve.sh with the solution directory mounted at /solution for a reference installation in a separate writable container. The matrix grades the identical solution/close.py directly.

| Scenario | Observable expectation |
|---|---|
| rollback | An abort on queue insertion leaves no receipt, mutation or request. Retry succeeds |
| crash | Stop the caller after a recorded effect but before its reply. Delivery retries the same adjustment and confirms exactly one effect |
| frozen | A 10 Wh posting corrected to 7 while offline produces +10 then -3 |
| slow | Withhold the first reply. The second receipt must commit within three seconds without overtaking |
| ordering | On recovery a later valid apply drains the older pending item first |
| replay | A dropped response, matching retry, conflicting ID and no-change receipt preserve history |
| conflict | The simulated service refuses acknowledgement with 409. Delivery remains pending until cleared |
| invalid | A decreasing reading is rejected without external effects. Its id remains reusable |
| tariffs | Two meters sharing a controlled unit retain the published tie order and sorted settlement |

Each case runs independently. An overall reward of 1 requires all nine. The service signals an event when a request arrives. The coordinator releases a paused response only after observing the target database state or reaching a deadline. Polling does not determine the relative launch order. Exact duplicate effects are counted by settlement key and JSON value. Grading inspects public rows and gateway observations, not implementation symbols.

## V3.1 review changes

The Docker entry point signals readiness immediately before Python starts. Elapsed worker time includes imports and waiting. The host still observes completion through Docker. The checker also inspects schema and trigger preservation, failed-head requests, a rejected array permutation, a non-acknowledging 204 and recovery from a missing Unix socket. Local TCP lacks the missing-socket case. A failed worker startup invalidates grading.
