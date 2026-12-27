# TAE-1 · accepted for offline fixture and oracle verification

The starting checkout on v2/stage-0 was 77b851078cadbf9b0c7a8f0c1e07b2770d889770. Its only edits were the approved [design](design.md), [task catalogue](tasks.md) and progress entry, committed separately as bf0a6c1. The [Stage 3 evidence](../stage3/acceptance.md) remains in force. Stage 3 is paused, G7 blocked and G8 open.

## What was verified

|Check|Result|
|---|---|
|Task set|30 distinct task IDs, five per category. The private expectations specify 15 answers and 15 abstentions. F01–F05 share one timeline and checkpoint set with task-specific defaults.|
|Independent oracle|30/30 matched the hand-authored expectations, including values, reasons, selected offsets, observation IDs, exclusions and gaps. Expectations were specified from the catalogue before any strategy output was inspected.|
|Production replay|30/30 matched the oracle and private expectations through the existing in-memory Service. C05 correctly distinguishes the missing requested minute from the returned neighboring candle.|
|Controls|All 30 cases exercised both baselines. Overwrite lost the original tick in R02 and an older surviving event in D03. Event-time-only admitted future knowledge in L01, R01 and D01. Both controls preserved the quality and uncertainty boundaries.|
|Integrity|Rejection checks covered hashes, duplicate keys, invalid numbers, noncanonical timestamps, broken chains, changed identity, tombstone payloads, post-delete revisions and inconsistent checkpoints.|
|Isolation|The strategy checks passed with the oracle calculation and expectation loader disabled. The oracle and baselines ran with the production fixture loader, Service and Journal.prefix disabled. No model invocation or network transport was used for evaluation.|
|Reproducibility|Seed 42 repeated the same per-task hashes. Seed 17 changed the traversal order while preserving per-task outcomes and private provenance.|

The controlled differences establish that the tests can detect temporal errors. In L04 overwrite returned the wrong event without crossing either boundary. In D01 a later deletion changed an absence without printing a future price. F03 retained the correct stale refusal but selected the wrong B observation. An equal-price variant of L05 also detected a wrong supporting ID. These are verification cases, not agent scores. The correlated F tasks are not independent samples.

The evaluation guard distinguishes a wrong tool, missing required checkpoint and wrong checkpoint before reading. F05 rejects the decoy comparison as the wrong tool. This is harness behavior. Production authorization and checkpoint handling have separate evidence. The public input is Case.prompt alone. Private outcomes, scenario labels, hidden rows and causal offsets remain outside it.

## Reproduce

Use the existing frozen Python 3.12 protocol environment. From the repository root, run the following in PowerShell with uv available.

```powershell
uv lock --check
$files = @(Get-ChildItem evaluation,tests/tae -Recurse -Filter '*.py' | ForEach-Object FullName)
uv run --no-sync ruff check $files
uv run --no-sync ruff format --check $files
uv run --no-sync mypy src/mcp_crypto evaluation tests/tae
uv run --no-sync python -m pytest -W error -q tests/tae
uv run --no-sync ruff check src tests/protocol tests/contract tests/domain tests/fault tests/stateful tests/performance
uv run --no-sync ruff format --check src tests/protocol tests/contract tests/domain tests/fault tests/stateful tests/performance
uv run --no-sync mypy
uv run --no-sync python -m pytest -W error -q
```

Local Windows CPython 3.12.16 passed **113 focused tests** and **156 existing tests**, including all five SDK probes, with zero skips. Ruff, formatting and strict mypy passed for both scopes. The lock check resolved 75 packages. Test XML is local under .repomix/tae1-focused.xml and .repomix/tae1-regression.xml. This run used the existing environment and an offline lock check. The regression suite uses its existing local loopback probes.

The production lock SHA-256 is 7bdfd36f579a73e41213d4feac007a737a728f4a79248a67c0ec780545d343f2. The production manifest SHA-256 is 7754f447e0e32cf25372873a45587d861cc136966697102bd604deaae2360188. Both match the baseline. Evaluation seals hash the canonical items arrays, independently of line endings. Catalogue 425508b4ccb2bc19a9dc5345e2cc5e01b28597bb9dbed3dedaa8965169b6aeff. Expectations b216355d7859590f34080c5d4ea3a0abbe0527a133a5aa29cb7949bec9d18eb0.

The catalogue is intentionally limited to the approved BTC/USD bid, one-minute candle and fixed mapping profile. The oracle is a reference for that profile. Agent scoring, full dispatch and model experiments remain gated. See [TAE-2 handoff](handoff.md).
