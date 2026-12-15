# V3.1 model trials

Each row uses one task hash, requested model and harness. Small samples are provisional. The provider did not expose a more precise serving snapshot. The interval is a two-sided 95% Wilson interval for pass@1. The estimate for three draws is omitted below three valid attempts.

| Model | Harness | Passes / valid | Invalid | pass@1 | 95% interval | pass@3 |
|---|---|---:|---:|---:|---:|---:|
| gemini-4-hydrogen-high | 1.5.31 | 5/5 | 2 | 100.0% | 56.6% to 100.0% | 100.0% |
| claude-opus-5-5 | 2.1.347 (Claude Code) | 3/3 | 4 | 100.0% | 43.9% to 100.0% | 100.0% |

pass@1 = c/n. For n ≥ 3, pass@3 = 1 − C(n−c,3) / C(n,3). Invalid trials consumed launch slots and are excluded from both estimates. Costs are unknown. No paid fallback was enabled.

## Trial-level evidence

| UTC start | Run | Requested model | Agent seconds | Reward | Classification and reason |
|---|---|---|---:|---:|---|
| 16:34:56 | [e6406635](../solver-runs/trial-claude-e6406635dba647f69a3132c843bcf51a/) | claude-opus-5-5 | 141.5 | 1 | valid — Read the supplied contract and ledger, serialized posting with BEGIN IMMEDIATE and delivery with flock, then tested with a mock gateway. All nine checks passed. |
| 16:34:57 | [112d33ae](../solver-runs/trial-agy-112d33aea83249028a7bff5e89b4e9d0/) | gemini-4-hydrogen-high | 14.0 | 0 | invalid — Headless CLI denied first directory listing. No engineering work possible. Untouched starter received 0. |
| 16:35:47 | [45664270](../solver-runs/trial-agy-45664270a0314f1b8c52bd874e73e1ea/) | gemini-4-hydrogen-high | 448.4 | 1 | valid — Inspected the supplied modules, measured interpreter startup and tested ordered delivery and restart behavior with a local gateway. All nine checks passed. |
| 16:36:31 | [1f5cc992](../solver-runs/trial-claude-1f5cc9926cbb4e0795a21195525c98d4/) | claude-opus-5-5 | 600.1 | 1 | invalid — Docker client exceeded 600 seconds. Claude reported success at 412.743 seconds and its recorded write matches the passing file. Excluded for infrastructure timeout. |
| 16:36:31 | [19e2febb](../solver-runs/trial-claude-19e2febb8df0471abc5019a1b7a047f2/) | claude-opus-5-5 | 263.3 | 1 | valid — Read the public task, implemented a deadline-aware sender with flock and immutable adjustment records, and ran its own local tests. All nine checks passed. |
| 16:37:50 | [6e72841e](../solver-runs/trial-claude-6e72841e44b5489d8f27adcc42ed8751/) | claude-opus-5-5 | 600.1 | 1 | invalid — Docker client exceeded 600 seconds. Claude reported success at 320.915 seconds and its recorded write matches the passing file. Excluded for infrastructure timeout. |
| 16:37:50 | [fc1a7fbf](../solver-runs/trial-claude-fc1a7fbf8e3f4226af5ad4313f58b286/) | claude-opus-5-5 | 132.8 | 1 | valid — Used the public contract and supplied modules, wrote a transactional posting path with an independent sender lock and exercised it against a mock HTTP service. All nine checks passed. |
| 16:38:00 | [423d6d53](../solver-runs/trial-agy-423d6d53333f4c8580ca2d64535b6b9a/) | gemini-4-hydrogen-high | 17.7 | 0 | invalid — Headless CLI reported an auto-denied shell action after the Python version and which python probe. It returned no answer or edits. The unchanged file received 0. |
| 16:38:02 | [234d0d53](../solver-runs/trial-agy-234d0d5328854859906d5879b006319d/) | gemini-4-hydrogen-high | 436.8 | 1 | valid — Used the public schema and transactional posting, refined local concurrency tests and preserved historical deltas. All nine checks passed. |
| 16:38:52 | [6341421c](../solver-runs/trial-agy-6341421c34f4475a89303c60c21d14e6/) | gemini-4-hydrogen-high | 514.3 | 1 | valid — Checked SQLite behavior, exercised the implementation against its own service and kept posting separate from network waits. All nine checks passed. |
| 16:38:54 | [f2a96238](../solver-runs/trial-agy-f2a96238582b431f9a49c27f8d03042e/) | gemini-4-hydrogen-high | 397.2 | 1 | valid — Checked signal and timing behavior, then tested a sender lock and atomic settlement records using local fixtures. All nine checks passed. |
| 16:38:56 | [0402ecdd](../solver-runs/trial-agy-0402ecddfe7f486e93f7e6c4ecf2d43a/) | gemini-4-hydrogen-high | 423.1 | 1 | valid — One scratch-file write was refused. The agent recovered using /tmp, submitted the worker and retained the receipt ordering invariant. All nine checks passed. |
| 18:01:20 | [6b774cdb](../solver-runs/trial-claude-6b774cdb2f884ab2a052215d7be216f6/) | claude-opus-5-5 | 2.3 | — | invalid — Claude Code failed to refresh expired OAuth credentials before any model action. No grade. The saved file is the untouched starter. |
| 18:01:20 | [b0e37a42](../solver-runs/trial-claude-b0e37a429da34872ac18f27a260c8369/) | claude-opus-5-5 | 2.1 | — | invalid — Claude Code failed to refresh expired OAuth credentials before any model action. No grade. The saved file is the untouched starter. |
