# Meter settlement under lost acknowledgements

**Liitos · AI Research Engineering Internship · Track 01 · Terminal-Bench**

[Private repository](https://github.com/ard714/liitos-track01-meter-settlement) · [Reproduction instructions](https://github.com/ard714/liitos-track01-meter-settlement#reproduce) · [Trial ledger](https://github.com/ard714/liitos-track01-meter-settlement/blob/main/experiments/reports/results.md)

**V3.1 is a Linux-validated prototype. Every valid solver passed, so the task missed the target of less than 40% pass@1.** The submission contains one original task, a reproducible grader and the evidence behind that finding.

## The engineering problem

A meter first reports 10 Wh. The gateway accepts the adjustment, but the worker crashes before receiving confirmation. A correction then reduces the total to 7 Wh. Recovery must preserve the original +10 and the later −3 in order, with one effective payment each. Meanwhile, the second clerk must be able to post the correction while the first reply is still pending.

The agent receives working billing code and repairs one file, `close.py`. A trusted host controls the Unix socket service and checks ledger state and gateway effects. Clean Docker workers run the submitted file offline. All nine scenarios must pass to earn 1.

## Validation and calibration

The Linux matrix produced all 27 expected outcomes across 243 scenario checks. The starter failed twice, the reference passed 20 consecutive trials and five deliberately faulty workers each failed their designated check. Two independently written alternatives passed separate evaluations and were excluded from scoring.

| Model | Passed / valid | Invalid | pass@1 | 95% Wilson interval | pass@3 |
|---|---:|---:|---:|---:|---:|
| Gemini 4 Hydrogen High | 5/5 | 2 | 100% | 56.6–100% | 100% |
| Claude Opus 5.5 | 3/3 | 4 | 100% | 43.9–100% | 100% |

The six exclusions comprise two command denials, two Docker client timeouts and two authentication failures. Both timed-out submissions passed grading. Codex produced no scored trial. These estimates are provisional and reported separately by model.

## What the trials revealed

Successful agents recognized that posting could be atomic locally while a separate sender serialized gateway calls. The supplied ledger and explicit delivery state made this approach accessible. The controls show that the verifier detects specific mistakes, but the sampled agents avoided them. A future revision could test recovery during a rolling upgrade with an older writer. That hypothesis needs fresh calibration.

The evaluated revision used an estimated 75 minutes of active assistant work through packaging. Unattended execution and unmeasured applicant time are documented in the [session record](https://github.com/ard714/liitos-track01-meter-settlement/blob/main/experiments/reports/session.md). The task is synthetic, with no upstream base commit or separate distribution licence.
