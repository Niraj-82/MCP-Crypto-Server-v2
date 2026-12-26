# Stage 2 traceability

[Plan](plan.md) maps files and dependencies. [G5](g5.md), [G6](g6.md), [contracts](contracts.md) and [security](security.md) give expected and actual results. Earlier domain evidence is in [Stage 1 traceability](../stage1/traceability.md).

|Requirement|Implementation|Gate and evidence|
|---|---|---|
|RQ01/02/24, A01, V07/14|runtime/stdio, asgi, gateway|G5/G6 test_lifetime, test_shutdown_inflight, test_stalled_stdin, test_disconnect, test_stdio_cancellation. Local pass for exercised paths.|
|RQ03–06/23/25, A02, V01/06/12|interfaces/mcp, runtime/stdio and asgi|G5 P01–12, test_wire, test_parity. See G5 limitations.|
|RQ07/08/16, V05, F-07|application/ports and queries, interfaces/rest, runtime/gateway|G5 test_grants, test_parity. Full grant before reads and delivery. No stale fallback.|
|RQ06/17, A13, V20|interfaces/rest.Cursor, application/history|G5 test_page_binding, test_cursor, test_history. Authenticated continuation, scoped repeats and expiry.|
|RQ17, F-04, H01–04|application/history|G5 test_history. Half-open end, finalized close, duplicates, leading gap and continuation. Provider retention tests outside scope.|
|RQ20/21, V04/22, F-06|domain/replay, adapters/fixture|G5/G6 test_corruption, test_three_frontiers, parity. No partial publication.|
|RQ02/24, V16/17|runtime/metrics and asgi|G5 test_perimeter, test_lifetime. Finite labels, retired routes and upgrade refusal.|
|RQ25, AT25|pyproject.toml and stage0 workflow|G6 locked matrix, sentinel, coverage, audit and mutation tests.|
|T01–14|runtime and fixture boundaries|See security report for individual outcomes.|
|X01/02/07/08, V13|domain and application|Existing regression suite retained. X05 added. X03/04/06 and valuation mutations belong to later capabilities.|

F-01 through F-07 dispositions are in [risks](risks.md). The scope is synthetic-1. Live, portfolio, advanced data, writers and distribution remain gated separately.
