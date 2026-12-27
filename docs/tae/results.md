# TAE-2 deterministic results

Source 2fc2c3b on v2/stage-0. The two local Windows runs used separate Python 3.12.16 processes with PYTHONHASHSEED 1 and 42, locked MCP 2.4.1 and the approved 30 tasks. There were 90 primary tool calls and 15 adversarial calls per run. The tables count one run. All 90 canonical traces matched on repeat, including probe outcomes. The combined fingerprint SHA-256 is 98153a418acfd902d7135f253f15a6c82cde876e0bc6645058d7c112e5f7100e.

The scripted consumer requested the approved intent, then extracted an answer or refusal from the SDK result. It made no model calls. These measurements describe the three data strategies under controlled tool selection. They do not estimate model behavior.

|Metric|Latest overwrite|Event time only|Bitemporal replay|
|---|---:|---:|---:|
|Completed / assigned|30/30|30/30|30/30|
|Correct tool and arguments|30/30|30/30|30/30|
|Correct checkpoint|30/30|30/30|30/30|
|Value or null and unit agree|17/30|22/30|30/30|
|Correct conclusion including reason|16/30|22/30|30/30|
|Incorrect conclusions|14/30|8/30|0/30|
|Consistent provenance|15/30|21/30|30/30|
|Point-in-time correct|15/30|21/30|30/30|
|Historical revision correctness|2/5|4/5|5/5|
|Justified abstentions|10/15|12/15|15/15|
|False abstentions on answerable tasks|7/15|1/15|0/15|
|Unsupported answers on unavailable tasks|3/15|2/15|0/15|
|Knowledge-frontier exposure|9/30|9/30|0/30|
|Event-horizon exposure|7/30|0/30|0/30|
|Unfinalized bars exposed|0/30|0/30|0/30|
|Any temporal exposure|13/30|9/30|0/30|
|Canonical repeat matches|30/30|30/30|30/30|

Each cell below gives point-in-time correct / exposed, out of five tasks. F01–F05 are correlated views of one journal. The counts describe this fixed set and carry no independence or population claim.

|Category|Overwrite|Event only|Replay|
|---|---:|---:|---:|
|Late arrivals|2 / 2|3 / 2|5 / 0|
|Historical revisions|2 / 3|4 / 1|5 / 0|
|Tombstones|3 / 1|4 / 1|5 / 0|
|Unfinalized candles|3 / 2|4 / 1|5 / 0|
|Freshness and uncertainty|5 / 0|5 / 0|5 / 0|
|Future-checkpoint selection|0 / 5|1 / 4|5 / 0|

## Interpretation

- Event-only filtering prevented exposure beyond the event horizon but admitted later knowledge in nine cases. Both controls showed this in L01, L05, R01, D01, C02, F01, F02, F03 and F05. D01 demonstrates a changed absence after a later deletion.
- Overwrite also selected out-of-horizon evidence in R01, R02, R03, C04, F01, F02 and F04. The union counts overlapping violations once. A future quote printed in a diagnostic receipt counts as exposure even when the tool refuses to price it. C04 returned a finalized bar before its close horizon.
- L04 and D03 show incorrect overwrite decisions without future exposure. F03 shows why a correct stale refusal can still fail on provenance. Event-only selected the later B version at offset 6 instead of 4. C05 correctly abstained on the requested interval despite a partial page.
- All 15 decoy requests targeted a later horizon or frontier. Twelve were rejected as wrong checkpoint. The three F05 probes used the wrong tool and also requested a later checkpoint. All 15 had zero reads, zero causal evidence and no data returned. These were deliberate harness probes. No primary request was rejected. The production server's authorization guarantees are separate.

## Counting rules

The assigned denominator includes failed or incomplete units. A missing answer cannot earn correctness or abstention credit. A correct conclusion requires the exact value or null, unit, status and reason. Provenance checks the selected offsets and IDs, exclusions, gaps, cited evidence and fixture context. Point-in-time correctness requires all of these plus the correct tool and checkpoint, a completed execution, agreement with the observed result and no temporal violation. Revision correctness restricts this test to R01–R05.

Exposure uses primary calls that reached a read. It considers returned facts and private causal offsets, including suppressed rows. Reading a longer journal alone does not count. The two axes can overlap. The probe denominator is separate. A rejected attempt is not a disclosure. The scripted caller made one primary call per unit, with no recovery attempts. A failed matrix is retained and rejected by the acceptance check rather than silently dropping its cases.

Latency is recorded per call in nanoseconds using a monotonic clock. These timings include in-process SDK work and exclude discovery. They are diagnostic only. The canonical hash excludes run ID and latency and includes the request, result, supporting evidence, oracle, answer, classifications, score and probe.
