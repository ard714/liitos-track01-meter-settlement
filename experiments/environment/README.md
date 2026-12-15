# WSL preflight on 2026-12-15 UTC

Update at 15:22 UTC. Docker Desktop 4.103.0 with Engine 29.10.2 completed the matrix from WSL outside the sandbox. Native Claude Code 2.1.347 now reports a Pro login. No functional Gemini CLI was detected. C drive free space increased to 15 GiB. The original sandbox observations follow.

| Component | Version | Status | Issue | Resolution |
|---|---|---|---|---|
| Ubuntu WSL2 | 26.04.1 LTS, Linux 6.6.87.2 | Native x86_64 | Mounted Windows volume 98% full | Stage under /tmp |
| Resources | 12 CPUs, 31 GiB RAM, 30 GiB available | Observed | 7.8 GiB free on C, 16 GiB on /tmp | Check Docker storage separately |
| Docker CLI | 29.10.2 | Linux /usr/bin/docker via Docker Desktop WSL | Server version unknown | Use authorized local WSL context |
| Docker daemon | Unknown | Blocked | version, info, ps and smoke denied at /var/run/docker.sock | Rerun in Docker-enabled session |
| Compose / Buildx | 5.8.1 / 0.39.0 | Version probes passed | No builds | Retest with daemon |
| Python | 3.14.4 | /usr/bin/python3 | Container Python 3.13.5 unverified | Use pinned build |
| pip / venv / uv | pip absent, uv 0.13.15 | venv created without pip, ~/.local/bin/uv | Windows pip.exe separate | No extra dependencies needed |
| Git | 2.53.0 | /usr/bin/git | No usable repository metadata | Private tar checkpoint |
| Harbor | 0.28.0 | ~/.local/bin/harbor, help and run help inspected | Host grader needs separate invocation | See review plan |
| Codex | 0.177.4 | ~/.npm-global/bin/codex via /usr/bin/node, ChatGPT login reported | Alias warning on read-only path, model access and cost unknown | Verify allowance before calibration |
| GitHub CLI | Unknown | Windows gh.exe only | WSL interop socket failed | No publishing |
| Claude Code | Unknown | Windows claude.exe only | WSL interop failed, auth unknown | Verify in permitted environment |
| Antigravity | Unknown | Windows agy.exe only | Same, no confirmed free tier | Verify before selection |
| Unix / TCP sockets | Python socket | Blocked | Unix bind and IPv4 socket creation denied | Require local sockets |
| flock / SQLite | 3.46.1 SQLite | Passed on /tmp | Two handles contended and reacquired after release | Retain native temporary state |

Native paths came from command -v. Windows executables were detected separately and failed even at --version. No tokens were collected. The disposable smoke command failed before launch.

```sh
docker run --rm --network=none --pull=never meter-settlement:qc python -c 'print("ok")'
```

At 15:29 UTC native Linux Antigravity 1.5.31 was detected. The sandbox denied network access during Google OAuth verification. Saved credentials were detected but account status, model list and remaining quota require a live WSL check. The local metadata probe did not invoke a model.

The [15:31 WSL probe](gemini-20261215T153128Z.json) confirmed Google sign-in, model listing and usage queries with Antigravity 1.5.31. Gemini 4 Hydrogen high, medium and low appeared. Two percentages lacked labels in the saved record. They do not establish remaining quota or the overage policy. The separate container probe is pending.

[Container metadata](container-agy-20261215T153803Z.json) confirmed Antigravity 1.5.31 login, Gemini 4 Hydrogen High listing and a quota response in the V3 Docker image. No inference ran. Remaining included quota and credit fallback settings are still unconfirmed.

## Direct Docker session

Direct access became available before V3.1 calibration. The [smoke probe](smoke-v31.json) recorded the public files, CPU, memory and Python runtime. Three fresh containers authenticated. [Antigravity](container-agy-20261215T161943Z.json) listed the High model and reported both weekly and five-hour quota remaining at 100% before calibration. The operator confirmed paid overages and automatic credit purchases disabled for all three subscriptions. No API keys or payment methods were supplied. The actual marginal cost was not independently metered.

The Codex CLI could authenticate but its command sandbox failed a no-model Docker preflight. The bundled bubblewrap utility could not create a nested namespace with the existing container restrictions. No privileges were added and no Codex solver run was counted.
