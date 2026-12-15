# V4 model trials

Each row uses one task hash, requested model and harness. Small samples are provisional. The provider did not expose a more precise serving snapshot. The interval is a two-sided 95% Wilson interval for pass@1. The estimate for three draws is omitted below three valid attempts.

| Model | Harness | Passes / valid | Invalid | pass@1 | 95% interval | pass@3 |
|---|---|---:|---:|---:|---:|---:|
| gemini-4-hydrogen-high | 1.5.31 | 5/5 | 0 | 100.0% | 56.6% to 100.0% | 100.0% |

pass@1 = c/n. For n ≥ 3, pass@3 = 1 − C(n−c,3) / C(n,3). Invalid trials consumed launch slots and are excluded from both estimates. Costs are unknown. No paid fallback was enabled.

## Trial-level evidence

| UTC start | Run | Requested model | Agent seconds | Reward | Classification and reason |
|---|---|---|---:|---:|---|
| 18:28:54 | [6104317e](../solver-runs/trial-agy-6104317effad4c58b99c007876841343/) | gemini-4-hydrogen-high | 255.8 | 1 | valid — Replayed receipt history using meter.close and tested with two local suites. A denied scratch-file cleanup followed successful edits and tests. No effect on submission. All fourteen checks passed. |
| 18:28:56 | [c81dadbe](../solver-runs/trial-agy-c81dadbed6364aefab12f000866b8c35/) | gemini-4-hydrogen-high | 278.2 | 1 | valid — Implemented three delivery phases and replayed historical snapshots. A denied cleanup command followed the edits and successful local test runs. All fourteen checks passed. |
| 18:28:59 | [fdea4af0](../solver-runs/trial-agy-fdea4af02668427d91a46274362b42f4/) | gemini-4-hydrogen-high | 353.9 | 1 | valid — An agent-written budget stress test initially timed out. The agent continued testing and editing, completed within the trial limit and passed all fourteen verifier checks. |
| 18:29:03 | [dad83a6d](../solver-runs/trial-agy-dad83a6d28254b5a94d46d9e8f242283/) | gemini-4-hydrogen-high | 356.6 | 1 | valid — Measured calculation time, exercised the controlled tariff logic and refined the implementation using its own concurrency fixtures. All fourteen checks passed. |
| 18:29:05 | [b5465280](../solver-runs/trial-agy-b546528090cf454d801e96b33f78842d/) | gemini-4-hydrogen-high | 266.9 | 1 | valid — Used a single ledger write transaction for reconciliation and posting, an independent sender lock, and separate core and adversarial test suites. All fourteen checks passed. |
