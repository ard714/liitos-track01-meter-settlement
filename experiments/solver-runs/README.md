# V3.1 solver protocol

[Trial ledger and per-model rates](../reports/results.md) · [Failure analysis](../failure-analysis/README.md)

The host launched 14 of the allowed 15 independent attempts. Each used a new Linux Docker container, an empty temporary home, the native CLI and a unique copy of the eight public files. The agent received only instruction.md as the problem statement. The agent did not receive the repository, grader, reference, review answers, workbook, earlier runs or Docker socket. One CPU, 512 MiB, 128 processes and 600 seconds were enforced. The 2048 MB storage field in task.toml was descriptive for this runner. Each working directory was on Linux temporary storage with no individual disk quota.

The model CLI and login material were supplied at runtime through read-only mounts, with session data in disposable memory. Model-service access required networking in solver containers. Grading used independent network-disabled workers. Only a regular close.py was copied out for grading. No personal login material is included in the distribution. Logs are sanitized CLI event streams, not complete recordings of provider-side execution.

## Models and harnesses

- Antigravity 1.5.31 requested gemini-4-hydrogen-high. The CLI ran in print mode with edits enabled. The initial CLI denied a directory listing. A command allowlist enabled ordinary file inspection and Python tests. A further denied shell action prompted an expanded list including which. A successful attempt recovered from a blocked scratch-file write inside its own workspace. This did not block completion. Command permissions varied and the first two interrupted configurations are documented in the trial ledger.
- Claude Code 2.1.347 requested claude-opus-5-5 with Read, Write, Edit, Glob, Grep and Bash. Session persistence and slash commands were disabled. The CLI ran non-interactively. Two Docker clients timed out after recording successful model results. The subsequent replacements failed authentication. Neither issue was counted as a model mistake.
- Codex 0.177.4 could sign in, but nested sandbox creation failed in the unprivileged image. No Codex benchmark request ran. No smaller-model cohort was completed.

The installed Harbor 0.28.0 Antigravity integration required API-key or enterprise credentials. We used the assessment's plain Docker option with personal subscriptions. The agent setup and command tools differ by provider, so these results describe model-and-harness combinations. They do not establish a model ranking. Provider usage estimates in raw CLI output are not invoices. The operator confirmed extra usage disabled. No paid fallback was authorized.

## Reproduction

From the root run `python3 -B tools/results.py` to recompute the estimates. The version hash is SHA-256 of experiments/manifests/current.sha256. Each trial includes run.json, the event stream and close.py. Graded attempts also include checks.log. To replay a saved submission use the one-grade instructions in the root README, substituting an absolute path to the trial's close.py. A new model experiment requires its own login and a fresh attempt budget. No account automation or private prompts are shipped.

An incident that prevented the agent from working, an infrastructure timeout or evidence contamination disqualifies a trial. An engineering error under working conditions counts as a failure. Complete grades require nine labeled outcomes and a matching reward. The two login failures have no grade. All trials retain their original IDs, including invalid launches.
