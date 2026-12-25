# Stage 2 handoff

Owner approval is required before starting Stage 2. Begin on `v2/stage-0` in Niraj-82/MCP-Crypto-Server-v2. Check the clean tree and lock digest against the Stage 1 acceptance record. Use the private FZ1 package as the normative reference.

The offline reader is `mcp_crypto.adapters.fixture.load()`. It returns a frozen journal only after full verification. The application accepts typed intents in `application.queries` and `application.history`. Only comparisons select an alternate checkpoint. A revised decision uses the original event horizon and first receipts, with later knowledge disclosed separately.

- Apply A01, A02 and A13 for transport lifecycle, perimeter, authorization and signed pagination. Pass the current grant service to every query. Recheck grants at delivery. Keep the fixture profile isolated.
- Map the four intents to modern MCP and REST. Project bounded, validated results with canonical numeric strings and UTC times. Preserve negative decisions, explicit gaps and reasons. The internal Python models are the inputs to this projection.
- Run G5 and G6 with the independent client, raw wire matrix, parity, cancellation, output pressure and mutation checks. Measure coverage and performance under the prescribed protocol. Keep Stage 0 and Stage 1 regression checks.
- Preserve the synthetic-only scope. Live access, valuation, writer durability, hosting and distribution each require their own authorization and gates.
