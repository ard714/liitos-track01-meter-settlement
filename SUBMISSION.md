# Meter settlement after migration

**Liitos · AI Research Engineering Internship · Track 01 · Terminal-Bench**

[Task](tasks/meter-settlement/instruction.md) · [Reproduce](README.md#reproduce) · [Trial ledger](experiments/reports/results.md) · [V3.1 baseline](https://github.com/ard714/liitos-track01-meter-settlement/tree/ccf80b4c29b918680b3899b17953ad157aa169)

## Finding

Gemini 4 Hydrogen High passed all five independent V4 trials. **The task missed the target of less than 40% pass@1.** The migration requirement was substantial enough to break the previous reference implementation, yet every sampled agent found a working approach.

## Engineering problem

Two meter receipts should have posted +10 Wh and −3 Wh. The old service posted nothing for the first and +7 Wh for the second. The ending balance is correct, but the charges belong to the wrong receipts. A repair must account for the missing +10 and the excess +10 on the second receipt without rewriting either payment.

The agent repairs one Python worker. It must reconcile each receipt, accept new corrections during a gateway stall and recover if the gateway processes a payment before its reply is lost. The public environment supplies the billing calculation. A trusted Linux host observes SQLite state and gateway effects while fresh Docker workers run the submitted file.

## Validation

The [Docker matrix](experiments/docker-qc/20261215T180902Z-namevmn_/audit.json) recorded 434 scenario outcomes across 31 trials. The starter failed twice, the reference passed 20 consecutive trials and all nine negative controls failed their intended checks. An [independent alternative](experiments/reviews/alternative/grade.log) passed all 14 checks. The [previous reference](experiments/reports/prior-reference/checks.log) passed the original nine and failed all five migration checks. Neither comparison counted toward calibration.

## Calibration

| Model | Valid passes | Invalid | pass@1 | 95% Wilson interval | pass@3 |
|---|---:|---:|---:|---:|---:|
| Gemini 4 Hydrogen High | 5/5 | 0 | 100% | 56.6%–100% | 100% |

All five workers reconstructed successive historical balances using the supplied meter calculation. The public schema and explicit payment order made that strategy accessible. The sample covers one model and one harness. Fixed fixtures and selected concurrency schedules limit what the verifier can establish. See the [failure analysis](experiments/failure-analysis/README.md) for the controls and limitations.

The task is original and synthetic. There is no upstream base commit or separate distribution licence. Estimated active assistant work across versions was about 110 minutes, plus minimal unmeasured applicant time. The [session record](experiments/reports/session.md) separates active estimates from elapsed time.
