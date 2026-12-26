# Stage 3 · acceptance withheld

The verified checkout started at f2f90352dd5f7744ee9f8e4d67ae1e6f232d0be5 on v2/stage-0. Both engineering commits were pushed to that branch. The previous G0–G6 acceptance remains scoped to its original evidence.

|Commit|Scope|Evidence|
|---|---|---|
|7c900795a235c6cc94e1edd2d56d3d56cf1cd39b|[Entry corrections and review controls](plan.md)|116 local passes. [Matrix 51990681034](https://github.com/Niraj-82/MCP-Crypto-Server-v2/actions/runs/51990681034) passed.|
|cded1b78ac9286caa416841bdc7031c914c3eee6|[Controlled peer, ownership and fault tests](g8.md)|156 local passes in 39.18 seconds. [Matrix 51992082948](https://github.com/Niraj-82/MCP-Crypto-Server-v2/actions/runs/51992082948) passed on Ubuntu and Windows.|

Windows Python 3.12.16, strict asyncio and warnings as errors. Zero skips, all five SDK probes, parity and the original 101 tests. Ruff lint, formatting, strict mypy and uv lock verification passed. SHA-256 7bdfd36f579a73e41213d4feac007a737a728f4a79248a67c0ec780545d343f2. The local package audit reported no known vulnerabilities and excluded the unpublished project. No new packages. The [Stage 2 security evidence](../stage2/security.md) and [operating limitations](../stage2/risks.md) remain relevant.

## Remaining work

- [G7](g7.md) is blocked by unresolved jurisdiction, applicable rights, permitted purpose and recipient, free access and clock evidence. No exchange calls were made. The native adapter and production transport require a qualified source.
- [G8](g8.md) has controlled evidence only. Complete the outstanding provider and transport checks. Keep the cache disabled. The protocol extra supplies the local parser. The existing fixture runtime has no path to the peer.
- G9 requires separate owner authorization and successful G7 and G8. The pilot would be one read with token and unit comparison. No live measurements exist.
- Obtain the original R2-02 and R2-03 descriptions for exact attribution. The behavior observed in the current implementation is recorded in the plan.

## Stage 4 handoff

Hold Stage 4 until Stage 3 is accepted and the owner separately authorizes the next scope. Start from the approved source, recorded policy and verified clock evidence. A second venue must pass its own G7–G9 and comparability checks. Advanced features have separate gates. No pilot or product release is authorized by this record.
