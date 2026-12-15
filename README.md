# Meter settlement after migration · Liitos Track 01

[Submission summary](SUBMISSION.md) · [Reproduce](#reproduce) · [Trial ledger](experiments/reports/results.md)

**V4 passed Linux Docker validation. Gemini solved 5/5 independent trials, so the task missed the target of less than 40% pass@1.**

A billing migration can leave the account balance correct and still charge the wrong receipts. If two changes should have been +10 and −3, recording 0 and +7 hides the fault in the total. A repair must preserve prior payments, attribute each change correctly and survive a lost gateway response while new corrections keep arriving.

[Agent instruction](tasks/meter-settlement/instruction.md) · [Public contract](tasks/meter-settlement/environment/contract.md) · [Verifier cases](tasks/meter-settlement/README.md) · [Failure analysis](experiments/failure-analysis/README.md)

## V4 evidence

| Artifact | Passes | Evidence |
|---|---:|---|
| Untouched starter | 0/2 | Both failed the intended recovery check |
| Reference implementation | 20/20 | All 14 checks in every trial |
| Nine negative controls | 0/9 | Each failed its designated scenario |
| Independent alternative | 1/1 | [All 14 checks passed](experiments/reviews/alternative/grade.log) |
| Previous V3.1 reference | 0/1 | Passed the original nine checks and [failed all five migration checks](experiments/reports/prior-reference/checks.log) |

The [Docker matrix](experiments/docker-qc/20261215T180902Z-namevmn_/audit.json) reports 434 scenario outcomes across 31 trials. Neither the historical comparison nor the three [independent reviews](experiments/reviews/README.md) counted toward model success.

## Model results

| Model | Valid passes | Invalid | pass@1 | 95% Wilson interval | pass@3 |
|---|---:|---:|---:|---:|---:|
| Gemini 4 Hydrogen High · Antigravity 1.5.31 | 5/5 | 0 | 100% | 56.6–100% | 100% |

All five agents reconstructed the receipt history using the supplied billing calculation. Gemini was the only scored model on V4. The V3.1 results below describe a different task version.

[Run-by-run ledger and intervals](experiments/reports/results.md) · [Protocol and invalid-run policy](experiments/solver-runs/README.md). The sample is preliminary. Fixed synthetic data and selected concurrency schedules limit generalization.

## Reproduce

Use Python 3.11+ from the repository root to verify the saved evidence and recompute scores offline.

```sh
python3 -B -m unittest discover -s tools -v
python3 -B tools/verify_release.py
python3 -B tools/results.py
```

To rebuild and rerun the matrix, use a disposable Linux host with a local Docker Engine and Unix sockets. The recorded matrix took about 18 minutes.

```sh
python3 -B tools/replay.py
```

Replay stages a clean copy under `/tmp`, runs `linux-qc.sh`, builds `meter-settlement:v4` and saves a new run under `experiments/docker-qc/`. Use one matrix at a time. After the build, grade individual regular files with the following commands.

```sh
python3 -B tools/grade.py tasks/meter-settlement/solution/close.py
python3 -B tools/grade.py experiments/reviews/alternative/close.py
```

Each scenario resets the ledger and gateway. The trusted Linux host launches network-disabled grading workers. Only close.py is collected. All 14 checks must pass for reward 1. A complete failing report scores 0. An incomplete run needs investigation. The plain Docker runner uses a trusted host verifier. Give the solver only the public instruction and the contents of the environment image. The repository includes hidden checks, reference code and previous submissions.

## History, origin and time

V1 and V2 each saw five of five Codex successes on a shared host. [V3.1](https://github.com/ard714/liitos-track01-meter-settlement/tree/ccf80b4c29b918680b3899b17953ad157aa169) recorded Gemini 4 Hydrogen High 5/5 valid with two invalid and Claude Opus 5.5 3/3 valid with four invalid. Each prior cohort had 100% pass@1 and pass@3. V4 changed the engineering contract and used fresh trials. No versions or models were pooled.

Original synthetic task developed with Codex from the applicant's earlier meter code. No external repository or upstream base commit. No separate redistribution licence granted. The [CPU-only Dockerfile](tasks/meter-settlement/environment/Dockerfile) pins Python 3.13.5 slim Bookworm by digest. Standard library only. About 110 active assistant minutes across versions, plus minimal unmeasured applicant time. See [environment and access](experiments/environment/README.md) and [time accounting](experiments/reports/session.md).
