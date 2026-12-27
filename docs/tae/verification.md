# TAE-2 · accepted for deterministic MCP evaluation

Baseline 53b7198 on v2/stage-0, two local commits ahead of 77b8510. The fast-forward included the approved [design](design.md) at bf0a6c1, [TAE-1](acceptance.md) at 53b7198 and the runner at 2fc2c3b. The original 30 tasks, private expectations, oracle and temporal selection rules are unchanged. The production fixture and lock hashes match TAE-1. Stage 3 remains paused, G7 blocked and G8 open.

## Verification

|Check|Observed evidence|
|---|---|
|SDK and contracts|The locked MCP 2.4.1 Client negotiated 2026-07-28 with a fresh in-process Server per unit. All 90 discoveries returned the same three production tool definitions. Successful and unavailable results used the same schemas and matched their text fallbacks.|
|Isolation|No listener, subprocess, model or credentials required. The SDK session is closed on success and timeout. Tests deny socket creation and private expectation loading, check task cleanup and exercise grant denial and input, output and call bounds.|
|Temporal controls|All 30 replay results agreed with the independent oracle, including supporting IDs and private causal offsets. Zero replay exposure. Both control arms detected the specified failure cases. All 15 adversarial calls were rejected before reads.|
|Repeatability|Two independent local processes matched 90/90 canonical traces. Each hosted platform also matched its own pair. See [results](results.md) for observations and denominators.|
|Local checks|156 regression tests including five SDK probes, plus 145 TAE tests including all 113 from TAE-1. Zero skips. Ruff, formatting, strict mypy and frozen lock checks passed.|
|Hosted checks|[Run 52060757937](https://github.com/Niraj-82/MCP-Crypto-Server-v2/actions/runs/52060757937) passed on Ubuntu and Windows at 2fc2c3b. Each ran 156 and 145 tests with zero skips. The workflow verified the lock, core and protocol installs, typing, lint, formatting and audit. Windows uv used file copies after hardlink warnings. The audit found no known vulnerabilities for audited packages.|

Five isolated mutation checks compared the production service output against the independent oracle in temporary copies. Unchanged controls passed. Each changed outcome failed an assertion. Removing the prefix cut failed L01, skipping the horizon failed R02, using revision times for arrival skew failed R04, admitting provisional bars failed C01 and reversing numeric tie order failed an L05 variant with frontier 5. The initial frontier mutation also exposed an out-of-range sidecar lookup. The direct service comparison isolated the semantic mismatch. No mutation was retained.

## Reproduce

Use the frozen Python 3.12 environment from the repository root. Choose fresh output directories. The commands below use PowerShell. The workflow executes the same two independent runs on both operating systems.

```powershell
uv lock --check
uv sync --frozen --extra protocol
uv run --no-sync python -m pytest -W error -q
uv run --no-sync python -m pytest -W error -q tests/tae
$env:PYTHONHASHSEED = '1'
uv run --no-sync python -m evaluation.tae.deterministic --output .repomix/tae2/first
$env:PYTHONHASHSEED = '42'
uv run --no-sync python -m evaluation.tae.deterministic --output .repomix/tae2/second --compare .repomix/tae2/first
```

For lint and type commands see [TAE-1](acceptance.md) and the [workflow](../../.github/workflows/stage0.yml). Each run saves private traces.jsonl and summary.json. The comparison validates the prior traces and writes repeatability.json. Local evidence is under .repomix/tae2, outside Git. The runner refuses to overwrite an existing run. The Trace model in [score.py](../../evaluation/tae/score.py) defines the versioned record. Generate its JSON Schema with `python -c "from evaluation.tae.score import Trace; import json; print(json.dumps(Trace.model_json_schema()))"`.

## Limits

The SDK uses direct in-process dispatch. The five-second per-unit timeout covers discovery, one primary call and an optional probe. It is cooperative and cannot interrupt synchronous computation. The fixed fixtures and two-call budget bound this workload. Transport conformance remains covered by earlier server gates. The harness enforces task scope and rejects decoys. These checks do not establish production checkpoint restrictions.

The consumer is a deterministic script with preselected arguments. Its inputs are the public task, canonical intent and projected results. The verifier holds the oracle and private sidecar. The verifier shares the same process. This is separation by interface, not a sandbox for untrusted code. The control projections use the requested checkpoint context and their actual selections. They carry no claim of independently verified production provenance. TAE-3 is [awaiting authorization](tae3-handoff.md).
