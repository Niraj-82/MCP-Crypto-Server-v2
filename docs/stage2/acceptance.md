# Stage 2 · accepted for the offline synthetic profile

Verified source 310924904058f1b32d49e31c0477e1860011573b on v2/stage-0. Scope is the local synthetic fixture. G5 passed the integration matrix. G6 passed on 26 December 2026 after the outstanding checks below. The earlier conditional verdict is superseded. Stage 3 still requires explicit owner authorization.

The [hosted matrix](https://github.com/Niraj-82/MCP-Crypto-Server-v2/actions/runs/51907303505) passed Ubuntu and Windows on 26 December 2026. Both ran 101 tests with zero skips, including the original 60, five SDK probes, the async sentinel and parity. Both passed lock verification, core and protocol installs, lint, formatting, strict mypy and audit. pip-audit reported no known vulnerabilities in audited packages and excluded the unpublished project. Windows uv copied files after hardlink warnings. The transient Linux type-check failure in the first run is documented in [changes](changes.md).

A clean Windows Git archive of the tested commit reproduced the core-only import, verified fixture digest and frozen protocol installation, then passed 101 tests in 22.56 s. Local coverage reached 343 of 378 branches. All 13 executed mutation controls detected regressions. The dependency lock and fixture digests match [G6](g6.md).

[Integration](g5.md) and [contract](contracts.md) results cover modern discovery, stdio, authenticated loopback, REST and three-checkpoint parity. [Security](security.md) records scoped grants, output limits, perimeter and redaction checks. [Traceability](traceability.md) links requirements to tests. [Risks](risks.md) records F-01 through F-07.

The [G6 closure](g6.md) verified a two-core, 4 GiB Windows job, completed five one-minute trials and a continuous 30-minute trace, and reviewed the entire lock against independent advisory sources. No applicable published advisory or unresolved high-impact offline defect was identified. The 101-test Windows regression rerun passed with zero skips and all five SDK probes. The lock check passed. No production code changed.

The steady trace returned 37,799 of 37,800 expected responses with one pre-ASGI client ReadError. The 100/s diagnostic showed client queueing and Uvicorn 503 admission failures. The observed overload, transient client working-set change and remaining uncertainty are recorded in [risks](risks.md). The verdict applies only to the frozen offline workload. It conveys no live or distribution approval.

[Stage 3 handoff](handoff.md) is for planning only. Offline exit is complete. Wait for explicit owner authorization before opening that scope.
