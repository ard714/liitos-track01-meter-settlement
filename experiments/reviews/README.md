# Independent reviews and decisions

Three fresh Claude Code 2.1.347 containers reported claude-opus-5-5. The [review directory](unscored-mur4s7kx/) records the file lists, request hashes, durations and independent submission. No session counted toward calibration. Tool use was disabled. Robustness was a static defensive review of copied sources, without a live adversarial execution or access to the reference. The alternative author received the allowed design excerpt without the reference design. Its solution used the same general sender-lock pattern, with separate connections and deadline-aware delivery. It passed all nine V3 checks and the wrapper emitted 1.

## Decisions for V3.1

- Fairness identified the posting, retry, ordering, rollback, recovery, concurrency, billing and acknowledgment requirements. Clarified operator guarantees, non-200 responses, the settlement key, waiting and the missing-socket case. No new requirement to handle malformed command syntax, bad input shapes or arbitrary output formatting.
- The grader now checks attempted requests during an outage or pause, alongside final payment order. Rejected retries include a reordered array. An additional HTTP 204 cannot confirm a settlement. A missing Unix socket must leave a durable receipt.
- Compare the schema and triggers with the operator-created definition before host queries. Reject linked ledger paths and disable trusted schema. Restrict worker privilege escalation and temporary storage. Time workers from a readiness signal and preserve the original deadlines.
- Remaining limits include fixed synthetic examples, potential races in observing host files, Docker exit latency, a controlled concurrency schedule and no exhaustive resource-exhaustion testing. This is not a hostile-code security certification. No claim that every possible invalid implementation is rejected.
- The original V3 QC results apply only to the frozen cleanup-1 manifest. The full V3.1 matrix and saved alternative passed on replay. A second set of independent reviewers assessed the revised wording and grader.

## V3.1 independent recheck

[Three new roles](unscored-xs1ud21l/) ran separately with Claude Code in the updated task image. The first robustness request timed out at 600 seconds. Its unscored retry returned a static assessment. Neither call counted as calibration. The second independent alternative returned [nine passes and reward 1](unscored-xs1ud21l/grade.log). Like the previous alternative it used a transactional outbox and separate sender lock. These passes demonstrate feasibility but do not establish coverage of every valid design.

The fairness list included posting rollback, semantic conflicts, differently ordered arrays, missing sockets, HTTP 204 and 409, immutable history, paused posting, ordered recovery and trigger preservation. No test assumes a lock name or checks code shape. Initial ledgers already satisfy the published invariants. Questions about repairing earlier broken ledgers, empty-queue contention and malformed invocation are outside the scored cases.

The second reviewer highlighted untested simultaneous healthy writers, crashes on either side of confirmation, large backlogs and the remaining semantic rejection modes. The schedule exercises overlap with a paused sender, not all serializable histories. A 100 ms host read timeout and fixed fixtures are limitations. Treat inconclusive timing as an incident for investigation. A file-type check cannot rule out every race on a live candidate-writable database. Run only in a disposable assessment environment. Local TCP mode is restricted to trusted development fixtures. No new outcome requirements were added for calibration.
