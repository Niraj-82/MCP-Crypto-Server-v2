# Remaining risks and finding register

- F-01. The single-market fixture uses conservative venue-wide refusal where time or mapping evidence is insufficient. Resolve relevance before multi-market fixtures or Stage 3, including unrelated and pre-mapping rows. No new fixture scope.
- F-02. Resolved. M5, M7 and M9 detected again.
- F-03. Keep whole-second fixture timestamps. Decide fractional precision before millisecond fixtures or Stage 3 ingestion.
- F-04. Resolved for finalized close visibility, gap and truncation reasons, numeric equivalence and conflicting duplicates. See [changes](changes.md).
- F-05. Reviewed. The current chain binds native identity and mapping ID. A winning quote with mismatched units refuses without fallback. Expanded unit or mapping revisions require an explicit identity decision and new tests before acceptance.
- F-06. Decoder and valid-digest regressions, numeric bound and reader/grant observations implemented. See [security](security.md).
- F-07. Implemented and tested across three interfaces. A request already delivered to the host cannot be recalled.
- Local-only profile. The service must be launched by a trusted owner. Host-level limits, operating system egress policy and complete transport cancellation under uncooperative peers require additional evidence. A response slot ceiling does not bound total RSS.
- G6 closed for synthetic-1. One HTTPX ReadError in 37,800 steady calls lacked a matching ASGI entry. The next request succeeded. The precise cause is unknown. The client working set rose briefly and returned near baseline. No sustained server growth was observed.
- At 100 scheduled calls/s the client accumulated work before sending and Uvicorn rejected excess connections. Pool timeouts and dropped arrivals varied by client configuration. All recovery phases succeeded. This is a measured overload limitation, with no production throughput guarantee. See [G6](g6.md).
- Independent advisory review found no affected locked versions. Feed lag, emerging disclosures, OS and interpreter status and release provenance remain outside that conclusion. See [security](security.md).
- Subsequent gates cover venue rights, source clocks, provider controls, live cache and dispatcher behavior, writer recovery and public distribution. No advance authorization.
