# Synthetic local demo

Use Python 3.12 and `uv sync --frozen --extra protocol`. Run `uv run --no-sync pytest -W error tests/contract/test_parity.py` to exercise the SDK and independent raw clients, stdio, authenticated loopback MCP and REST. The test creates its own secret and closes the listener. No venue, API key or model is required.

For a direct stdio session launch `uv run --no-sync python -m mcp_crypto.runtime.stdio` under a trusted local user with a minimal environment. Send one JSON message per line. The modern profile negotiates via server/discover and per-request metadata. This example reads the original decision.

```json
{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28","io.modelcontextprotocol/clientCapabilities":{}},"name":"compare_quotes","arguments":{"market":{"base_id":"BTC","quote_id":"USD"},"venues":["A","B"],"metric":"bid","checkpoint_id":"c4"}}}
```

Change the checkpoint to c5 for unavailable with stale B and c6r for the revised decision. Expect 198.02 and 99.50 bps at c4 and c6r respectively. These values are descriptive, with the original event horizon retained. Close stdin to stop.

For loopback use runtime.asgi.loopback(port) to obtain the configured server and a fresh secret. Keep it in memory and pass it privately to the client. Run the server's serve coroutine on the owner loop. Use the exact 127.0.0.1 host and port, Bearer authentication and JSON POST. REST accepts the arguments object at /api/v2/compare_quotes. MCP uses /mcp with the modern revision, method and name mirrors. See the parity test for a working client. Avoid environment proxies and access logging.
