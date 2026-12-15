# Meter settlement · Liitos Track 01

[Submission summary](SUBMISSION.md)

**V3.1 · Linux Docker validated · Difficulty target missed.** One original Terminal-Bench-style prototype. A billing worker must preserve signed corrections when a settlement gateway accepts a request but loses its reply. Another clerk must still be able to post during a stalled delivery. The worker has to recover in order without settling twice.

[Agent request](tasks/meter-settlement/instruction.md) · [Public contract](tasks/meter-settlement/environment/contract.md) · [Nine checks](tasks/meter-settlement/README.md) · [Failure analysis](experiments/failure-analysis/README.md)

## Results

The [V3.1 matrix](experiments/docker-qc/20261215T155548Z-nzpb9dzf/audit.json) took 564 seconds on Ubuntu WSL2 with Docker Engine 29.10.2. All 27 trial outcomes matched the predeclared expectations. The final container inventory was empty.

| V3.1 artifact | Passes | Interpretation |
|---|---:|---|
| Untouched worker | 0/2 | Missing recovery and durable delivery state |
| Reference | 20/20 | All nine checks passed every time |
| Controls A–E | 0/5 | Each failed its intended check |
| Independent alternative | 1/1 | [Nine passes](experiments/docker-qc/20261215T155548Z-nzpb9dzf/alternative.log), wrapper reward 1 |

Two unscored Claude reviewers independently wrote alternatives with additional design context, one per revision. Both passed V3.1. The [review record](experiments/reviews/README.md) covers fairness, alternative implementations and static robustness checks. The second [alternative grade](experiments/reviews/unscored-xs1ud21l/grade.log) is separate from the matrix.

## Independent calibration

| Model | Passes / valid | Invalid | pass@1 | 95% Wilson interval | pass@3 |
|---|---:|---:|---:|---:|---:|
| Gemini 4 Hydrogen High | 5/5 | 2 | 100% | 56.6–100% | 100% |
| Claude Opus 5.5 | 3/3 | 4 | 100% | 43.9–100% | 100% |

**Both small samples exceeded the below-40% target.** All valid submissions used a similar approach to atomic posting and ordered recovery. Six launches were excluded for command permissions, timeouts or authentication. Codex could not launch its nested sandbox and had zero scored runs. No results were pooled. [Run ledger](experiments/reports/results.md) · [Protocol and limitations](experiments/solver-runs/README.md)

Earlier shared-host Codex cohorts reported GPT-6 without exact snapshots. V1 and V2 each had 5/5 successes, or 100% pass@1 and pass@3 per version. Those small, procedurally isolated cohorts measured different tasks. Earlier V3 Windows checks and the repaired Docker replay each produced 0/2 starter, 20/20 reference and 0/5 control passes.

## Reproduce

Use a Linux host with Python 3.11+, Docker and local Unix sockets. Run from the repository root. The first four commands verify saved evidence, run offline tests and recompute rates. The last rebuilds and grades from scratch, including the alternative.

```sh
sha256sum -c experiments/manifests/current.sha256
python3 -B -m unittest discover -s tools -v
python3 -B tools/audit_qc.py experiments/docker-qc/20261215T155548Z-nzpb9dzf
python3 -B tools/results.py
python3 -B tools/revalidate.py
```

Run one matrix at a time. The runner stages verified sources in a fresh Linux temporary directory, invokes linux-qc.sh and stores new logs under experiments/docker-qc. Each case starts a new ledger and gateway. For one grade use the following from tasks/meter-settlement. Substitute a trusted host copy of the submitted close.py for solution/close.py.

```sh
docker build -t meter-settlement:qc environment
export REWARD_DIR="$(mktemp -d)"
sh tests/test.sh solution/close.py
cat "$REWARD_DIR/reward.txt"
```

The plain Docker route uses a trusted host verifier and network-disabled candidate workers. Only the public environment and instruction belong in the solver workspace. All nine checks must pass for reward 1. A complete failing report scores 0. Investigate incomplete logs or launch failures separately.

## Provenance and limitations

Original synthetic task developed with Codex from the applicant’s previous meter calculation and ledger. No upstream commit or separate distribution licence. Python standard library only. The [Dockerfile](tasks/meter-settlement/environment/Dockerfile) pins Python 3.13.5 slim Bookworm by digest. The [environment report](experiments/environment/README.md) distinguishes WSL access from sandbox restrictions. Fixed fixtures and bounded schedules cannot establish correctness under every interleaving.

Estimated active assistant time was about 75 minutes, plus minimal unmeasured applicant time. The [time record](experiments/reports/session.md) separates active estimates from unattended runs and gaps.
