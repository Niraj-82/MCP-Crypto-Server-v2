# Stage 2 handoff

Owner approval is required before starting Stage 2. Begin on `v2/stage-0` in Niraj-82/MCP-Crypto-Server-v2. Check the clean tree and lock digest against the Stage 1 acceptance record. Use the private FZ1 package as the normative reference.

The offline reader is `mcp_crypto.adapters.fixture.load()`. It returns a frozen journal only after full verification. The application accepts typed intents in `application.queries` and `application.history`. Only comparisons select an alternate checkpoint. A revised decision uses the original event horizon and first receipts, with later knowledge disclosed separately.

- Apply A01, A02 and A13 for transport lifecycle, perimeter, authorization and signed pagination. Pass the current grant service to every query. Recheck grants at delivery. Keep the fixture profile isolated.
- Map the four intents to modern MCP and REST. Project bounded, validated results with canonical numeric strings and UTC times. Preserve negative decisions, explicit gaps and reasons. The internal Python models are the inputs to this projection.
- Run G5 and G6 with the independent client, raw wire matrix, parity, cancellation, output pressure and mutation checks. Measure coverage and performance under the prescribed protocol. Keep Stage 0 and Stage 1 regression checks.
- Preserve the synthetic-only scope. Live access, valuation, writer durability, hosting and distribution each require their own authorization and gates.

## Mandatory integration checks (Helium F-07)

- Supply a non-null current Grants service on every MCP and REST request for all four intents. Reserve the optional default for local synthetic use. Test denial before any read and recheck the full grant at delivery, including unavailable outcomes. Suppress delivery on revocation or partition change.
- Project an explicit allowlist of wire schema fields for structured results, text fallback and REST. Use the two-decimal range_bps string. Exclude exact_bps, internal Fraction values and unprojected fields. Test both success and negative branches for schema validity and parity in G5/G6.

See the [post-review record](post-review.md) for deferred decisions.
