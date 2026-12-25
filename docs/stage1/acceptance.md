# Stage 1 acceptance

The synthetic offline core implements FZ1 identity, exact arithmetic, strict time quality and deterministic replay. The four application queries use one verified reader. A supplied grant service is checked before reading and again before returning any result. The repository includes only the packaged synthetic generation.

## Evidence

The verified implementation is `c276ebe7cadc2bcb4bbbcaa2da3e0e925f4aa52d` on `v2/stage-0`. The domain commit is `0b3fa0f`, the fixture and oracle commit is `95c8f62` and the grant correction is `c276ebe`. The working tree was clean at the verified revision. The evidence commit contains documentation only.

[Hosted verification](https://github.com/Niraj-82/MCP-Crypto-Server-v2/actions/runs/51730213917) ran on 25 December 2026. Ubuntu used CPython 3.12.16 and Windows used CPython 3.12.10. The local Windows run used CPython 3.12.16. Each run passed 57 tests, including all five original SDK probes, with zero skips. The hosted jobs checked lock freshness and byte equality, installed the core and protocol profiles from the frozen lock, and passed Ruff, formatting, strict mypy and the no-skip sentinel. The local and hosted audits found no known vulnerabilities in the audited dependencies. The local project is absent from PyPI and was excluded from package advisory matching.

- Dependencies unchanged. Lock SHA-256 `7bdfd36f579a73e41213d4feac007a737a728f4a79248a67c0ec780545d343f2`.
- Manifest SHA-256 `7754f447e0e32cf25372873a45587d861cc136966697102bd604deaae2360188`.
- FZ1 freeze record SHA-256 `be1c5eda4f52ba5ac555f951ccb151dc8c172deccfb62de7157ffff80ba02446`.

## G3 passed

The reader verifies the pinned manifest, segment and payload digests, schema, offset continuity and revision lineage before exposing data. Replay reduces by logical event, suppresses tombstones, applies the horizon, resolves mappings and selects by event time and numeric revision offset. Quality runs on the winners. First arrival and revision time remain separate.

|Checkpoint|Selected offsets|Observed decision|
|---|---|---|
|c4|3, 4|198.02 bps|
|c5|5, 4|Unavailable, B stale|
|c6r|3, 6|99.50 bps, revised|

Exact rational tests covered 5,049 ordered price pairs, display ties, scale and precision boundaries. X01, X02, X07 and X08 passed. A moved or deleted B never revives its older value. Earlier decisions survived future suffixes. Unknown time, excessive skew and overlapping mappings refused strict comparison. Three temporary source mutations at `95c8f62` failed their targeted tests as expected. These substituted market identity, lexical offset order and revision receipt for original arrival.

## G4 passed

The fixture path ran with DNS and socket creation denied. The loader is synchronous and owns no background tasks. The manifest and segment handles close before the caller can suspend. Tests injected failure and interruption at both acquisition points, repeated cancellation at the caller suspension and verified the task set returned to baseline. A deliberately omitted close triggered the release assertion. The test then released the handle. Corruption tests refused readiness.

## Corrections and limits

Early oracle drafts used missing or duplicate offsets and replaced an amendment with a deletion. The corrected tests append valid journal rows and compare analytical fields independently of the manifest digest. A review found that only comparison checked grants. All four queries now enforce the same checks and have denial and revocation coverage.

The bundled data covers bid replay. Candle coverage uses constructed test journals. Offline pages report incomplete coverage when truncated. Signed continuation, transport serialization, production authorization and performance measurement belong to the later gates. No live data or portfolio valuation is enabled. See [traceability](traceability.md) and [handoff](handoff.md).
