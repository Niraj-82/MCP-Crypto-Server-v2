# Stage 2 · conditional pass

Verified source 310924904058f1b32d49e31c0477e1860011573b on v2/stage-0. Scope is the local synthetic fixture. G5 passed the exercised integration matrix. G6 has conditional evidence. Full offline exit and Stage 3 readiness remain pending.

The [hosted matrix](https://github.com/Niraj-82/MCP-Crypto-Server-v2/actions/runs/51907303505) passed Ubuntu and Windows on 26 December 2026. Both ran 101 tests with zero skips, including the original 60, five SDK probes, the async sentinel and parity. Both passed lock verification, core and protocol installs, lint, formatting, strict mypy and audit. pip-audit reported no known vulnerabilities in audited packages and excluded the unpublished project. Windows uv copied files after hardlink warnings. The transient Linux type-check failure in the first run is documented in [changes](changes.md).

A clean Windows Git archive of the tested commit reproduced the core-only import, verified fixture digest and frozen protocol installation, then passed 101 tests in 22.56 s. Local coverage reached 343 of 378 branches. All 13 executed mutation controls detected regressions. The dependency lock and fixture digests match [G6](g6.md).

[Integration](g5.md) and [contract](contracts.md) results cover modern discovery, stdio, authenticated loopback, REST and three-checkpoint parity. [Security](security.md) records scoped grants, output limits, perimeter and redaction checks. [Traceability](traceability.md) links requirements to tests. [Risks](risks.md) records F-01 through F-07.

Conditional limits include the missing fixed-memory repeat, long steady trace and full independent transitive advisory review. Pressure testing controlled the send boundary. No host isolation or RSS guarantee is inferred. The load sweep showed backlog at 100 scheduled requests/s. No live or distribution readiness claim follows from this result.

[Stage 3 handoff](handoff.md) is for planning only. Require offline exit and explicit owner authorization before opening that scope.
