# Repository map

See [progress](docs/PROGRESS.md) for current scope and [traceability](docs/stage1/traceability.md) for individual gate cases. Paths below start at src/mcp_crypto unless specified. pyproject.toml defines the wheel, optional protocol dependencies and test discovery. uv.lock pins the environment.

## Offline execution

The package marker __init__.py is inert. Use runtime/stdio.py for the default local entry point or runtime/asgi.py for explicit loopback. A caller loads a Journal, constructs a typed intent and calls an application function with the Reader and optional local Grants. Authorization wraps the read and delivery. Results are internal models.

```mermaid
flowchart LR
  Stdio --> Gateway
  Loopback --> Gateway
  Gateway --> MCP
  Gateway --> Service
  MCP --> Service
  Service --> queries
  Service --> history
  Caller --> fixture.load
  fixture.load --> config
  fixture.load --> Journal
  Caller --> queries
  Caller --> history
  queries --> ports
  history --> ports
  ports --> Reader
  Journal -. implements .-> Reader
  queries --> replay
  history --> replay
  replay --> quality
  quality --> identity
  quality --> numbers
```

|File|Responsibility and interfaces|Tests under tests/|
|---|---|---|
|runtime/config.py|ROOT, MANIFEST_SHA256 and MAX_BYTES anchor fixture verification.|fault/test_fixture.py|
|fixtures/synthetic/manifest.json|Generation and segment integrity metadata.|fault/test_fixture.py|
|fixtures/synthetic/segment-1.json|Synthetic mapping, quote and candle records.|domain/test_replay.py, test_queries.py|
|adapters/fixture.py|load → verify → read and row. Decode bounded files, reject duplicate keys and construct Journal or raise FixtureError.|fault/test_fixture.py|
|domain/identity.py|Model, Market, Instrument, native IDs, intervals and canonical UTC through microseconds.|domain/test_replay.py, test_quality.py|
|domain/numbers.py|quantity and price parse bounded values. midpoint and range_bps use Fraction. display rounds for presentation.|domain/test_numbers.py|
|domain/quality.py|Observation and Checkpoint. quality evaluates freshness and clock evidence. alignment checks comparability. Uses identity and numbers.|domain/test_quality.py|
|domain/replay.py|Candle, MappingRow, QuoteRow, CandleRow and Journal. identity and reduce_rows handle revisions. resolve and select apply mapping and visibility rules. Reader defines the read interface. Uses identity, numbers and quality.|domain/test_replay.py|
|application/ports.py|Re-exports Reader. Grant, Grants and authorized guard access and delivery with Denied on failure.|domain/test_queries.py|
|application/queries.py|compare_quotes and get_ticker accept CompareQuotes and GetTicker. Use select, quality, alignment and numeric helpers for Result, Comparison and Receipt.|domain/test_queries.py|
|application/history.py|list_markets and get_ohlcv accept ListMarkets and GetOHLCV. Resolve mappings and aligned candles into MarketPage and CandlePage.|domain/test_queries.py|

## Stage 2 boundaries

|File|Responsibility|Tests under tests/|
|---|---|---|
|interfaces/rest.py|Service binds the four typed inputs to queries and history. Cursor signs scoped positions. Output validates closed projections and safe failures.|contract/test_parity.py, fault/test_perimeter.py|
|interfaces/mcp.py|SDK Server registration, modern dispatch, discovery, mirrors and structured/text result pair. Uses Service.|protocol/test_wire.py, contract/test_parity.py|
|runtime/config.py|LocalGrants and FIXTURE_VENUES define synthetic authority. Gateway validates configured subsets and delivery readiness.|fault/test_perimeter.py|
|runtime/gateway.py|Bounded duplicate-free JSON, admission, deadlines, response leases and final grant check. Owns SDK and Service.|fault/test_perimeter.py|
|runtime/stdio.py|Bounded LF framing, concurrent request IDs, cancellation and serialized stdout.|protocol/test_wire.py, contract/test_parity.py|
|runtime/asgi.py|loopback creates a local Uvicorn server and separate secret. App validates perimeter, routes to Gateway and observes disconnects and lifespan.|fault/test_perimeter.py, protocol/test_wire.py|
|runtime/metrics.py|Finite method, route and status labels.|fault/test_perimeter.py|

See [Stage 2 plan](docs/stage2/plan.md) for A01–02, A13 and gate mapping. Applications use verified fixture checkpoints. No live provider is installed.

## Stage 3 controlled peer

The [Stage 3 plan](docs/stage3/plan.md) and [source decision](docs/stage3/g7.md) govern the isolated test path. No exchange is enabled.

|File|Responsibility|Tests|
|---|---|---|
|application/market_data.py|Immutable peer Key, Provider, Permit and typed failures.|contract/test_wire_counts.py|
|adapters/live/transport.py|Fixed IPv4 loopback GET, one write per permit, bounded h11 response and explicit connection cleanup.|contract/test_wire_counts.py|
|adapters/live/synthetic.py|Closed synthetic ticker and fixture provenance.|contract/test_wire_counts.py|
|runtime/dispatch.py|Bounded queues, send ledger, spacing, retry credits and health epochs.|contract/test_wire_counts.py|
|runtime/coordinator.py|One producer per key, waiter deadlines, grace, revocation and draining.|stateful/test_flights.py|
|runtime/cache.py|Optional ordered observations with bounded cost and freshness checks.|performance/test_cache.py, stateful/test_flights.py|

## Temporal Agent Evaluation

The [TAE-1 record](docs/tae/acceptance.md) covers the fixture and oracle. [TAE-2](docs/tae/verification.md) adds in-process SDK execution and deterministic scoring. Paths here start at the repository root. Run tests/tae explicitly. The production wheel and default test discovery exclude this workstream.

|File|Responsibility|
|---|---|
|evaluation/tae/fixtures/catalogue.json|Sealed tasks, timelines, checkpoints and public question text. Only Case.prompt is model-visible.|
|evaluation/tae/fixtures/expectations.json|Private hand-authored answers, selected IDs, gaps and causal offsets.|
|evaluation/tae/schema.py|cases, expectations and journal_for validate the evaluation profile, hashes, typed intents and chains.|
|evaluation/tae/oracle.py|Standard-library evaluate and Outcome. Checks the raw prefix, horizon, clock policy, evidence and exact arithmetic independently.|
|evaluation/tae/strategies.py|read and check_scope. Two isolated selectors use common quality and arithmetic. The replay arm calls interfaces/rest.Service with a task-local Journal. Read.dependencies is private.|
|tests/tae/test_catalogue.py, tests/tae/test_strategies.py|Catalogue and oracle agreement, negative controls, scope, isolation and seeded reproducibility.|
|evaluation/tae/dispatch.py|Session exposes three read-only MCP tools. Checks normalized intent, checkpoint, grants and call limits before selection.|
|evaluation/tae/score.py|Answer, Call, Score and Trace schemas. Scores observed results against private expectations and checks both frontiers.|
|evaluation/tae/deterministic.py|Fresh SDK client and server per task and strategy. Runs the matrix, records JSONL, verifies probes and compares independent runs.|
|tests/tae/test_mcp.py, tests/tae/test_score.py|SDK discovery, projection, lifecycle, negative controls and score checks. CI invokes tests/tae separately.|
|evaluation/tae/ollama.py|Loopback HTTP client for installed models. Checks identity, tools, response limits and unloading.|
|evaluation/tae/model_runner.py|[TAE-3](docs/tae/tae3.md) schedule, fresh SDK sessions, model interaction, version 2 traces, resume and offline rescore. Uses dispatch, score, strategies and oracle.|
|tests/tae/test_model_runner.py|Offline test doubles and real in-process MCP. Check isolation, qualification, error handling, scoring, repeat agreement and resumption.|

## Verification and legacy

- tests/contract/test_sdk_smoke.py runs sdk_probe.py for protocol feasibility. scripts/stage0/guard/sitecustomize.py guards offline execution. tests/fault/test_lifetime.py covers cleanup. The Stage 0 workflow runs these alongside domain and fault checks.
- Legacy v1 uses root tests/test_*.py and tests/conftest.py. See [compatibility](docs/compatibility.md) and [baseline](docs/baseline.md).
- Private FZ1 current documents by prefix. Final_03 decisions, 04 system boundaries, 05 interfaces, 06 algorithms, 07 contracts, 08 failure cases, 09 security, 10 verification and 11 traceability. Use Freeze_03 for gates and Freeze_04 for sequencing.

### Legacy paths from repository root

- server.py wires routers, rate limiting, error handlers and metrics. config.py defines Settings. models/request_models.py and models/response_models.py define endpoint schemas. See test_error_handling.py and test_metrics.py.
- routers/historical.py serves OHLCV and calls analytics/indicators.py for sma and ema. See test_historical.py.
- routers/real_time.py handles ticker, book and trades plus realtime/websocket_handler.py stream_prices. See test_real_time.py.
- routers/utils.py handles discovery, status, validation and analytics/portfolio.py calculate_portfolio_value. See test_portfolio.py.
- services/exchange_client.py provides ExchangeClient. validation_service.py checks exchanges and symbols. cache_service.py provides Cache (test_cache.py). rate_limit_service.py provides RateLimiter. metrics.py records observe_request.
