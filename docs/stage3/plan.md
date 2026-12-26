# Stage 3 engineering

Start at f2f90352dd5f7744ee9f8e4d67ae1e6f232d0be5. Preserve the four offline tools and pinned fixture. Resolve entry findings, qualify a single source, exercise A03–07 locally, then check G7 and G8 before seeking separate pilot consent. A single read and cache measurements belong to G9. History needs separate approval.

## Entry decisions

- F-01. Resolve surviving mappings at the event. Ignore unrelated instruments and events strictly before the first known mapping. An unknown native ID or a mapping gap still blocks selection. Missing time blocks a potentially relevant instrument. An overlap involving the requested market blocks a potential winner. Rank by event and offset before checking units and quality.
- F-03. Retain whole-second Z timestamps and require exactly six fractional digits for nonzero microseconds. Reject excess precision and alternate spellings. Source resolution is separate from representation. The pinned fixture uses seconds and explicit millisecond bounds. A native adapter must declare its own granularity or leave it unknown.
- F-05. Bind unit to quote identity and canonical market to mapping identity. A change of asset or unit requires a new identity. Keep corrections to prices, event evidence and effective intervals within their existing chain. Preserve original receipt and epoch. No expanded revision API.
- R2-01. Ignore valid notifications on stdio except cancellation of a matching typed request. Malformed envelopes still return invalid_request. Fixture venue authority is an immutable subset of the configured synthetic catalogue.
- R2-04. Seven independent source copies produced seven assertion failures. Cursor venue and digest each failed test_page_binding. Query and repeated Host each failed test_perimeter with 422 instead of 401 and 421 respectively. Boolean cancellation removed the valid response in test_stdio_notifications. Unknown parameters yielded 200 in test_matrix. Readiness removal yielded 200 in test_delivery_readiness. Controls passed on unchanged code.
- R2-02 and R2-03. The supplied authorization names these findings without their descriptions. Attribution requires the review text. Current HTTP notification handling returns empty 202 for initialized and cancelled envelopes after perimeter and version presence checks. Stdio permits concurrent requests and serializes writes. Duplicate active IDs return invalid_request with null ID. A completed handoff cannot be recalled.

The [Stage 2 risk register](../stage2/risks.md) remains the operational baseline.
