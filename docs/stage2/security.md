# Security verification Â· synthetic fixture

Use the [G5 matrix](g5.md) and tests/fault/test_perimeter.py. Results apply to the localhost and trusted subprocess profiles. Deployment and provider controls have separate release gates.

|ID|Expected behavior and test|Result|
|---|---|---|
|T01|Missing, invalid, duplicate authentication and insufficient grants fail closed. test_perimeter, test_boundaries, test_grants.|Pass. 401/400 or source_denied, no unauthorized reads. No delegated identity profile.|
|T02|Reject invalid Origin and Host, duplicate Host. test_perimeter, test_boundaries.|Pass. 403/421. Fixed loopback bind, proxy headers disabled.|
|T03|No provider requests. test_offline blocks DNS and sockets.|Pass for fixture reader. Live redirect and DNS rules deferred.|
|T04|Static catalogue and no caller-controlled authority. test_parity, test_matrix.|Pass for tool metadata and unknown methods. No parameter mirroring extension.|
|T05|Bound bytes, nodes, nesting, time and concurrent output. test_boundaries, test_pressure, test_encoded_limit.|Pass for tested caps. 65th busy, all 64 released. Transport buffering and hard memory ceilings remain separate.|
|T06|Duplicate, compressed, malformed and nonfinite input refused. test_boundaries, test_corruption.|Pass. No partial fixture publication.|
|T07|Fixture only. No shared response cache. test_page_binding.|Pass for scope binding. Cache isolation outside this profile.|
|T08|Lock, workflow permissions, pinned actions, package audit. CI and baseline.|Pass for the locked offline profile. Independent range review below. Distribution provenance and container verification remain release gates.|
|T09|No sensitive material in errors, logs or metric labels. test_perimeter, test_error_redaction, test_matrix.|Pass for tested canaries. Unknown paths collapsed to one tuple. No general log-sink certification.|
|T10|Revalidate all grants on completed decisions. test_grants.|Pass. Reader spies and grant counters cover all four tools and negative decisions. Partition substitution prevented delivery.|
|T11|Token tampering, restart, scope changes and expiry. test_cursor, test_page_binding.|Pass. Same-query repeat works. No arbitrary session handles.|
|T12|Reject unsafe settings and old surfaces. test_lifetime, test_perimeter.|Pass for tested local configuration and retired endpoints. Deployment isolation requires separate evidence.|
|T13|Fixed executable and argument vector, stdout protocol only. test_raw_stdio, test_stdio_frames.|Pass for framing. Trusted parent remains responsible for environment and process supervision.|
|T14|Pinned digest, offsets and verified generation. test_corruption.|Pass. Valid-digest truncation and oversize denied, generic fixture_invalid only.|

The Stage 0 sitecustomize guard denies all IP connections and therefore cannot cover loopback client tests. The fixture test uses direct socket denial. The integration tests deliberately use local sockets. These checks do not constitute an OS-level egress policy.

## T08 independent dependency review

On 26 December 2026, 08:41–08:44 UTC, checked all 74 PyPI entries in the [lock](../../uv.lock) at the exact versions against [OSV batch queries](https://google.github.io/osv.dev/post-v1-querybatch/) and the [GitHub Advisory Database](https://docs.github.com/en/rest/security-advisories/global-advisories). The local project has no published coordinate. All 73 installed third-party distributions matched after name normalization. The remaining httpx2-jsfetch 1.0 is Emscripten-only. All 259 wheel and 73 source archive entries carry SHA-256 hashes.

OSV returned 74 empty results. GitHub returned no exact-version matches across reviewed, unreviewed and malware queries. A historical mcp 1.20.0 control returned eight records. Independently fetched paginated reviewed advisories by package name and the [Python SDK's own advisories](https://github.com/modelcontextprotocol/python-sdk/security/advisories). Deduplicated by GHSA, then evaluated 224 applicable version ranges in 211 records against the lock using packaging.specifiers. Zero overlaps. This second check included a vendor record missing from the global results.

|Exposure|Pinned versions and applicability|
|---|---|
|MCP|mcp and mcp-types 2.4.1. The [HTTP body advisory](https://github.com/modelcontextprotocol/python-sdk/security/advisories/GHSA-fmmv-w9g8-j3gc) affects versions below 1.29.1 and 2.0.0 through 2.0.x. The [session](https://github.com/modelcontextprotocol/python-sdk/security/advisories/GHSA-jpw9-pfvf-9f58), [WebSocket](https://github.com/modelcontextprotocol/python-sdk/security/advisories/GHSA-vj7q-gjh5-988w) and [rebinding](https://github.com/modelcontextprotocol/python-sdk/security/advisories/GHSA-9h52-p55h-vw2f) ranges are older. The five newer OAuth, redirect, schema and session findings end before 2.2.0 on the 2.x line. The local path uses per-request dispatch, bounded JSON, no WebSocket or delegated OAuth. The [TypeScript finding](https://github.com/advisories/GHSA-46jr-4wx8-v453) concerns npm packages.|
|HTTP parsing|h11 0.16.0 is at the [chunk framing fix](https://github.com/advisories/GHSA-vqfr-h8mv-ghfj). Starlette 1.11.2 and python-multipart 0.0.37 exceed the [form limit](https://github.com/advisories/GHSA-82w8-qh3p-5jfq) and [query parsing](https://github.com/advisories/GHSA-5rvq-cxj2-64vf) ranges. Uvicorn 0.58.0 serves the JSON-only ASGI app.|
|Client and concurrency|HTTPX2 and HTTPcore2 2.18.2 exceed the [SOCKS/WebSocket range](https://github.com/advisories/GHSA-7mj9-2mp8-4m2p). AnyIO 4.16.0 exceeds the [process groups range](https://github.com/advisories/GHSA-3w57-8xmc-8v26). The local client uses loopback, no proxy.|
|Identity and tooling|PyJWT 2.15.0 and cryptography 51.0.1 exceed the [JWK](https://github.com/advisories/GHSA-pxh4-856f-4h89) and [DNS validation](https://github.com/advisories/GHSA-m2h6-j472-rp4c) ranges. The fixture uses a local bearer secret. Audit tooling pulls requests 2.34.2 and urllib3 2.8.1, outside the [Deflate range](https://github.com/advisories/GHSA-gh4c-6fx4-qh6g). No provider sends.|

Raw queries and responses are local under .repomix/g6. Reproduce with OSV querybatch using PyPI name/version pairs and GitHub GET /advisories with ecosystem=pip and affects=name@version, then repeat with names alone for range comparison. These feeds overlap and can lag upstream disclosures. The review covers published package advisories at the recorded time. It does not establish future safety, interpreter or OS patch status, or artifact provenance.
