# Security verification · synthetic fixture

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
|T08|Lock, workflow permissions, pinned actions, package audit. CI and baseline.|Pass for locked install and audited packages. GitHub advisory API returned no matching mcp 2.4.1 records on 26 December 2026. Full independent transitive review and release provenance remain outstanding.|
|T09|No sensitive material in errors, logs or metric labels. test_perimeter, test_error_redaction, test_matrix.|Pass for tested canaries. Unknown paths collapsed to one tuple. No general log-sink certification.|
|T10|Revalidate all grants on completed decisions. test_grants.|Pass. Reader spies and grant counters cover all four tools and negative decisions. Partition substitution prevented delivery.|
|T11|Token tampering, restart, scope changes and expiry. test_cursor, test_page_binding.|Pass. Same-query repeat works. No arbitrary session handles.|
|T12|Reject unsafe settings and old surfaces. test_lifetime, test_perimeter.|Pass for tested local configuration and retired endpoints. Deployment isolation requires separate evidence.|
|T13|Fixed executable and argument vector, stdout protocol only. test_raw_stdio, test_stdio_frames.|Pass for framing. Trusted parent remains responsible for environment and process supervision.|
|T14|Pinned digest, offsets and verified generation. test_corruption.|Pass. Valid-digest truncation and oversize denied, generic fixture_invalid only.|

The Stage 0 sitecustomize guard denies all IP connections and therefore cannot cover loopback client tests. The fixture test uses direct socket denial. The integration tests deliberately use local sockets. These checks do not constitute an OS-level egress policy.
