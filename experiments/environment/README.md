# Reproduction environment

Ubuntu 26.04.1 under WSL2, x86-64. The trusted orchestration host used Python 3.14.4 and Docker Desktop with the Linux engine. The V4 image uses Python 3.13.5 slim Bookworm with a pinned base digest. The Python standard library supplies the calculation, ledger, HTTP client, Unix-socket service and grader. The build copies eight public files into /work. The service and ledgers are synthetic. Only the build may need the registry. Model CLIs require provider connectivity during calibration.

The solver receives an independent writable copy of those files, a fresh home and the exact public instruction. The separate grading route has no worker network. Candidate containers mount only a read-only submitted file, a fresh writable state directory and the read-only directory containing the local socket. Worker capabilities are dropped. State lives under Linux /tmp. Use a dedicated disposable Docker host. The state file is candidate-writable, so file checks at the host boundary do not provide a guarantee against actively hostile programs.

The assessment permits a plain Docker equivalent. Harbor 0.28.0 was inspected. Its Antigravity integration expects API or enterprise credentials. The native subscription CLI and separate host verifier preserve the included-allowance constraint. No Docker socket, project repository, hidden tests or previous answer is mounted into a solver. The host handles review and grading evidence. The network-enabled agents and offline workers have different trust roles.

## Observations

The [offline smoke run](smoke.json) recorded CPython 3.13.5, a one-CPU quota and 512 MiB memory, with the eight expected files and no Docker socket or grading directories. The reference [installer digest](installation.sha256) matched the supplied implementation. The [matrix](../docker-qc/20261215T180902Z-namevmn_/run.json) completed in 1,058 seconds. Its [build log](../docker-qc/20261215T180902Z-namevmn_/stderr) records the pinned base and resulting [image ID](../docker-qc/20261215T180902Z-namevmn_/image). An empty remaining file records that no V4 grading containers remained after the run. The [unit log](../reports/unit.log) records eleven passing offline regression tests.

The Gemini personal CLI authenticated in the V4 container. Before the cohort, the service reported 95% weekly and 79% five-hour quota remaining. These were point-in-time observations. No paid fallback was requested. During V3.1, Codex nested sandbox creation was denied and Claude replacement logins expired. Neither account was used in V4.
