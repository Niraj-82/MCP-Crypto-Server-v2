# Helium Stage 1 follow-up

The independent review approved the pinned synthetic-1 scope with non-blocking findings. G3 and G4 stand. The test-only revision `9c42ab49d432fd7b19eac14492811928bd9b42d8` closes F-02. Production code, the frozen architecture and the dependency lock are unchanged.

## F-02 resolved

Each test passed on the original code and failed its assertion when the named check was removed in a separate temporary copy. The copies were discarded.

|Mutant|Regression and observed failure|
|---|---|
|M5_quality_drops_local_error|test_local_error_counts_toward_freshness checks 1,000 ms elapsed plus 1 ms source uncertainty. Local error of 3,999 ms passes at the boundary. At 4,000 ms the mutant incorrectly accepted stale evidence.|
|M7_unit_check_removed|test_unit_mismatch_blocks_older_quote appends a USDT quote at offset 7 for the BTC/USD mapping. A must be excluded with unit_mismatch and the older tick at offset 3 must never be used as fallback. The mutant returned 99.50 bps.|
|M9_quality_drops_epoch_check|test_checkpoint_epoch_mismatch changes only the checkpoint epoch. The mutant accepted the observation instead of returning clock_unknown.|

Local Windows CPython 3.12.16 passed 60 tests with warnings treated as errors, including five Stage 0 probes, with zero skips. Ruff lint and formatting, strict mypy and the lock check passed. [Hosted run](https://github.com/Niraj-82/MCP-Crypto-Server-v2/actions/runs/51732474629)

## Deferred decisions

These are proposed resolution milestones for follow-up work. The existing fixture remains single-market and uses whole-second timestamps.

|Finding|Milestone|Decision and verification needed|
|---|---|---|
|F-01 · Market relevance|Document policy by G6. Resolve before multi-market fixtures or Stage 3.|A timeless, unmapped or pre-mapping row can block an unrelated venue query. Define potentially relevant rows and whether unmapped symbols require venue-wide refusal. Test unrelated ETH/USD, earlier pre-mapping rows and genuinely ambiguous BTC/USD for quotes and candles.|
|F-03 · UTC precision|Before millisecond fixtures or Stage 3 ingestion.|Define canonical fractional widths and zero padding by declared granularity. Current round-trip accepts whole seconds and nonzero six-digit fractions. Cover milliseconds, microseconds, explicit zero fractions and invalid separators or offsets.|
|F-04 · Candle coverage|Before Stage 2 history parity at G5.|Decide whether horizon visibility requires the close time or the opening time of a finalized candle. Specify simultaneous page_limit and incomplete reasons and whether numerically equal lexical variants conflict. Test the horizon boundary, truncation with a leading gap and equivalent OHLC tokens.|
|F-05 · Revision identity|Before accepting expanded mapping or unit revisions, review by G6.|Decide whether unit changes invalidate a quote chain and whether changing base, quote or type requires a new mapping ID. Test denial or explicitly permitted corrections. Current query checks still refuse incompatible units.|
|F-06 · Decoder and evidence|Before G6 fixture and authorization verification.|Reject nonfinite JSON constants at decode, test valid-digest truncation and oversize, and distinguish guard coverage while preserving safe public errors. Use reader spies and grant counts on denied, allowed and unavailable paths. Clarify whether the 57-character bound permits extra leading zeroes within the 38-significant-digit limit.|

F-07 is mandatory for Stage 2 integration. See the [handoff](handoff.md).
