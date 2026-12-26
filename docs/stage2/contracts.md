# MCP and REST contract verification

Use [local demo](../local-demo.md) and tests/contract/test_parity.py. The official MCP 2.4.1 client negotiates 2026-07-28, lists four read-only tools and calls each over stdio and HTTP. The independent client sends raw JSON via HTTP and subprocess pipes. REST POST uses /api/v2/{tool_name}. Compare complete payloads, validate against advertised output schemas with jsonschema and parse the text fallback. All eight parity cases passed on Windows.

|Operation|Observed result|
|---|---|
|list_markets|A, BTC/USD spot. Synthetic capability metadata.|
|get_ticker|A bid 100. Ask unavailable, null data.|
|get_ohlcv|No bars in the pinned fixture. Null data, explicit gap in receipt. Synthetic extended test verifies two pages and exact offsets.|
|compare_quotes|c4 198.02, c5 unavailable with stale B, c6r 99.50. Same horizon for c4 and c6r, later knowledge separately recorded.|
|Invalid partial string|REST 422 and MCP execution error with isError true. Completed negative decisions have isError false.|

Completed envelopes contain schema_version 2, mode fixture, result status, reasons, data and receipt. The MCP wrapper adds resultType complete and serverInfo. No unprojected exact_bps. Gateway rejects malformed JSON, duplicate fields and oversized frames before dispatch. Modern discovery replaces the legacy initialize handshake. Unknown methods return 404 / −32601, unknown tools return invalid params and known invalid arguments return a typed error. No resume, server-initiated requests or public capabilities.

The fixture permits direct local use of the application. All wire paths use explicit Grants. Loopback uses a distinct launch secret with exact Host and optional same-origin validation. Identity metadata never grants access.
