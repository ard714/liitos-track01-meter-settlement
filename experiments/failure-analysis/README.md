# Evidence audit

The inherited Windows logs show two starters missing pending rows, both scoring zero. The reference has 20 identical nine-pass reports. Each control scored zero on its target scenario. Additional downstream failures can follow the same defect.

| Control | Target | Fault |
|---|---|---|
| A | rollback | Sent before a trigger aborted the posting |
| B | crash | Recorded confirmation before receiving the reply |
| C | frozen | Sent 7 and 7 from current bills instead of +10 and −3 |
| D | slow | Held the writer lock while waiting for the gateway |
| E | ordering | Delivered the second receipt before the first |

The inherited Docker directory contains 20 identical reference successes and complete zero rewards for C and E. Both starters and A, B and D hit assertions and then an uncaught cleanup exception. They have **no final reward**. Their partial logs cannot prove a passing QC matrix. Image identity and build output for those runs are unavailable.

## Verifier defect

Releasing the reply during cleanup lets a worker exit before the Docker CLI returns. Polling the CLI did not establish that the container was running. All five interrupted reports say the container was already stopped. The revised cleanup waits for the client after a failed kill and checks that the exact container is gone. A remaining container, failed daemon lookup or launch error still propagates. Cleanup also attempts the other workers and closes the gateway on error. Deliberate crash injection still requires a successful kill for a live client.

QC now preserves earlier runs, checks for all nine outcomes and requires a missing-history failure in the starter's frozen scenario. See the [diff](../manifests/cleanup.patch) and [mocked tests](../docker-qc/cleanup-tests.log). No scenario, timeout, reference, public instruction or control changed.

## Initial sandbox infrastructure

Original and revised scripts and the staged replay stopped at docker version with exit 1. These are infrastructure failures before grading. No new image build, digest resolution, Unix gateway, crash, concurrency, reward file or container teardown was validated. The Dockerfile copies only enumerated public files. The driver specifies no worker network, a read-only candidate and a separate trusted host gateway. These are inspection findings. The external run below subsequently exercised this route.

The 12-second contract is per invocation. The V3 cleanup-1 finish method waits up to 12 seconds from the wait call, which can be later than launch for concurrent commands. The gateway barrier also has a five-second arrival check. Review timing fairness before scoring. The inherited logs cannot establish compliance for every schedule.

## External WSL resolution

The [completed replay](../docker-qc/20261215T151244Z-uzcm_wma/run.json) resolved the pinned base, built the image and recorded all 243 scenario outcomes across 27 trials. Both starters failed frozen history. All 20 references passed every scenario. A through E each failed their target and scored zero. No settlement containers remained at the final check. QC used direct verifier stdout. Reviews followed this run. Scored calibration remains pending.

## V3.1 revalidation

The [new matrix](../docker-qc/20261215T155548Z-nzpb9dzf/audit.json) matched the current source hashes. Both starters attempted a later receipt while the first was unavailable. A issued a request before rollback, B confirmed before the reply, C reconstructed 7 and 7, D blocked the second receipt, and E reversed the two payments. All five scored zero. No reference trial failed. The saved independent alternative earned 1 again.

The worker now signals readiness before Python starts. The time remaining at finish is calculated from that signal. The five-second first-request barrier and Docker shutdown latency remain timing limitations. No observed failure is attributed to an independent solver.

## V3.1 difficulty assessment

**The observed task was too easy for the tested cohorts.** Gemini passed five of five valid attempts. Claude passed three of three. There is no common solver failure to attribute. The low-pass target cannot be supported by excluding correct results or counting infrastructure incidents. The [run ledger](../reports/results.md) lists the evidence and reason for each decision.

All eight valid submissions were distinct. Each used BEGIN IMMEDIATE, the supplied adjustment history, a pending settlement record, flock and a monotonic clock. The public schema already provides a receipt sequence and confirmation field. The supplied ledger makes billing changes in a caller-owned transaction. The gateway defines a stable idempotency key. These useful interfaces leave a familiar transactional outbox problem, which both cohorts solved reliably on the tested inputs. Fixed fixtures and limited overlap schedules may also make passing easier than production correctness.

Two Gemini runs returned an unchanged starter after headless permissions blocked commands. Two Claude runs passed grading but reached a 600-second Docker client timeout. Their recorded file writes match the graded bytes, and the CLI reported completion after 412.743 and 320.915 seconds. They remain excluded under the infrastructure rule. Counting them would leave Claude's observed pass rate unchanged. Two replacement launches never authenticated. None of the six invalid runs supports a claim about solver difficulty.

Only one launch remained. A new version could require reconstructing missing postings from immutable historical receipts without duplicating previous payments. That would need an explicit recovery contract, new controls and independent recalibration. One remaining attempt cannot support that workflow. The validated task and all original scores were retained.
