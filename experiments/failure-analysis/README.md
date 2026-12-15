# V4 validation findings

The new scenario is a partially posted historical import. The correctness condition is per receipt and per bill coordinate. For example, the correct changes +10 and −3 and the legacy changes 0 and +7 both end at 7. The correct repair entries are +10 and −10. Reversing an old settlement or sending the correct amount in full again would change the customer's net payment.

## Grader controls

The [matrix audit](../docker-qc/20261215T180902Z-namevmn_/audit.json) records all failures per trial. Controls may have downstream failures beyond their target. Control results are excluded from solver statistics.

| Control | Target check | Reason for rejection |
|---|---|---|
| A | rollback | Gateway observes a payment for an aborted posting |
| B | crash | Confirmation recorded before the response |
| C | frozen | Current bills replace historical signed changes |
| D | slow | A paused delivery delays a second writer past the deadline |
| E | ordering | The newest payment overtakes the head |
| F | attribution | An already balanced total hides two offsetting errors |
| G | residual | Full corrected amounts ignore what was previously posted |
| H | residual | A fresh receipt jumps ahead of a repair |
| I | cutover | An aborted apply leaves a committed reconciliation |

The unchanged [V3.1 reference](../reports/prior-reference/close.py) passed the original nine checks and failed the five V4-specific ones. Its [log](../reports/prior-reference/checks.log) provides a separate regression comparison. No prior answer was supplied to a solver.

## Boundaries

The oracle uses hand-calculated examples, fixed fixtures and selected overlapping schedules. A successful test cannot establish behavior under every possible crash, data size, schema manipulation or interleaving. The paused cases trigger on actual requests and observe committed rows. The contention case accepts both serial orders, but the OS may schedule the two commands consecutively. A 100 ms SQLite observation timeout and Docker teardown overhead can still affect loaded hosts. Review infrastructure symptoms independently of code defects.

## What happened in the five trials

**5/5 valid passes.** There were no invalid V4 trials and no common scored failure. All five distinct files imported meter.close, reconstructed historical balances, compared signed differences with the original adjustments, and coordinated posting and sending with BEGIN IMMEDIATE and flock. The [trial ledger](../reports/results.md) links each input, transcript and grade. The public schema and explicit three-group ordering made the problem tractable. Computing past states from immutable payloads let the agents use the supplied calculation instead of inventing a migration strategy from incomplete information.

Two transcripts record denied shell cleanup actions after the candidate had been written and tested. The commands involved removing temporary tests. They did not prevent a submission. Another agent encountered a timeout in its own stress test and continued editing. The worker finished within the trial budget and its final grade was complete. These are distinct from a failed launcher or a missing grader outcome. All five returned exit zero, produced regular files, used the requested model and passed clean verification. No evidence of access to hidden files or previous attempts was observed.

The 95% Wilson interval for pass@1 is 56.6% to 100%. A five-trial sample cannot establish universal success. It provides no support for the below-40% goal. The V3.1 reference comparison demonstrates an added requirement, while Gemini's outcomes show no measurable reduction in the observed pass rate. The contract and checks were frozen before calibration. All 19 launches authorized across versions have been used. No further redesign or model call followed.
