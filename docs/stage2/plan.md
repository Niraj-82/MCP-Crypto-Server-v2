# Stage 2 · local synthetic integration

Owner authorized Stage 2. Start on v2/stage-0 at 689f8f2 with clean Git status. The diff from 6507288 contains only context documentation and configuration. Original main 1ea6c3d and destination main 91bbfa6 match the transition record via remote reads. Destination development head 6507288.

Windows CPython 3.12.16, uv 0.13.15, frozen protocol install and lock check succeeded. SHA-256 7bdfd36f579a73e41213d4feac007a737a728f4a79248a67c0ec780545d343f2. uv fell back to copying files. Pytest -W error passed 60 including five probes, zero skips. Ruff, format and strict mypy passed. pip-audit --local reported no known vulnerabilities and excluded the unpublished local package.

Critical path follows Freeze_04, Final_05–10 and the Stage 1 handoff. Settle candle boundaries, implement shared decisions and projection, then bounded stdio, authenticated HTTP and parity. Verify the full Freeze_03 gates before acceptance.

|Scope|Files and dependencies|Failure and evidence|
|---|---|---|
|F-04, H01–06|application/history.py, domain/replay.py. Require finalized close by horizon, preserve half-open windows and compare exact numeric values. Track real gaps independently of truncation.|domain/test_queries.py tests closure, duplicates, conflicting values and leading gaps before G5.|
|A13, F-07, V05/06/20|interfaces/rest.py shared typed inputs and closed projections over existing queries, history, Reader and Grants. Bind continuation to principal, policy, query, fixture and expiry.|contract/test_parity.py and fault/test_perimeter.py exercise all intents, denied reads, delivery revocation, cursor reuse, tampering, schema and fallback equality.|
|A01–02, P01–12, X05|interfaces/mcp.py with locked SDK types, runtime/stdio.py and runtime/asgi.py. Bound before parsing, enforce modern mirrors, cap concurrent work and hold response leases through delivery.|protocol/test_wire.py exercises SDK and independent clients, 64 KiB edges, invalid RPC, cancellation, deadlines, disconnect and 64 blocked writers. G5 requires all three paths and checkpoints.|
|T01–14, V12/16/17|runtime/config.py and metrics.py. Explicit local auth, fixed Host and Origin, reject legacy upgrades and retire HTTP routes. Finite labels and redacted errors.|fault/test_perimeter.py tests invalid credentials, canaries, 10,000 paths and cleanup. No live access.|
|F-06, G6|adapters/fixture.py, fault/test_fixture.py, numeric tests, docs/local-demo.md, pyproject.toml and existing CI. Keep F-02, document F-01/05 by G6 and retain F-03 deadline.|Verify valid-digest corruption, no outbound access, clean locked OS matrix, no skips, ≥90% core branch coverage, mutations, advisory audit and Final_10 measurements. Record deviations and blockers.|

Record changes, gates, contracts, security, traceability, risks, acceptance and handoff here. Maintain progress and map. Refresh local snapshot after stage completion. Stop before Stage 3.
