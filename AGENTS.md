# MCP-Crypto-Server-v2

Read this file, [REPO_MAP.md](REPO_MAP.md) and [docs/PROGRESS.md](docs/PROGRESS.md) first. Follow the current handoff for authorized scope. Use the map to select files, then `rg` for symbols and `git diff` for changes. Read historical evidence only for specific questions. For security and correctness, inspect the full relevant source, callers and tests. Compressed context is for navigation only.

## Boundaries

- Check `git status -sb` and the lock digest against acceptance before implementation. Work on `v2/stage-0` only. Preserve unrelated edits. Commit verified, scoped changes when authorized. No main changes, merges, releases or pushes without separate approval. Stage 3 engineering is authorized. A separate owner decision and G7/G8 are required before a pilot.
- Private FZ1 governs. Start with `architecture/freeze/Freeze_05` (record), `Freeze_03` (gates) and `Freeze_04` (roadmap). Consult `architecture/current/Final_03` through `Final_11` by topic. Preserve the freeze and document discrepancies. Keep legacy v1 isolated.
- Keep domain logic pure, application queries behind typed ports and fixture I/O in the adapter. Synthetic offline data only. No venue calls, live services, distribution or credentials in code or evidence.
- Verify pinned manifests, byte limits and journal integrity before reads. Preserve exact bounded arithmetic, UTC, source identity, original receipts and decision horizons. Respect corrections, tombstones, explicit gaps and unavailable outcomes. Never fall back to stale rows.
- Follow the handoff's mandatory grant and wire projection checks for future integration. Keep the optional grant default local to synthetic use.

## Verification

Use Python 3.12, strict mypy, Ruff and pytest strict async mode. Preserve uv.lock. Run targeted tests during changes and the full applicable gates at milestones. Check skips and report actual results. See .github/workflows/stage0.yml for probe counts and audit.

```sh
uv lock --check
uv sync --frozen --extra protocol
uv run --no-sync ruff check src tests/protocol tests/contract tests/domain tests/fault tests/stateful tests/performance
uv run --no-sync ruff format --check src tests/protocol tests/contract tests/domain tests/fault tests/stateful tests/performance
uv run --no-sync mypy
uv run --no-sync pytest -W error
```

## Permanent maintenance

Maintain this context without prompting. Update REPO_MAP.md with file, responsibility, interface or dependency changes. Refresh docs/PROGRESS.md at meaningful milestones with state, evidence and next gate. Link existing handoffs for detail.

Automatically regenerate the local compressed snapshot after each completed implementation stage, significant architectural change and before independent AI review. Run after committing the inputs. Skip routine edits and commits. Keep outputs and tools ignored. Check the header against the actual file list and discard snapshots if the source changes during generation. Use local execution only, without hooks, CI or indexing services.

Before using .repomix/context.md, read its `Source Git commit` header. Compare with HEAD using `git diff --name-status <commit> HEAD -- src tests scripts pyproject.toml repomix.config.json .gitignore` and check `git status --porcelain` for local changes. For minor drift inspect the changed source directly. Discard context with missing or unknown provenance. Check the pack summary for omissions and security warnings.

Install the official CLI once from the repository root.

```powershell
npm install --prefix .repomix/tools --ignore-scripts --no-audit --no-fund repomix@1.19.0
```

Regenerate locally from the root in PowerShell.

```powershell
$sha = git rev-parse --verify HEAD
if ($LASTEXITCODE) { throw "Missing source commit" }
$status = git status --porcelain --untracked-files=all
if ($LASTEXITCODE) { throw "Unknown working tree" }
$state = if ($status) { "dirty" } else { "clean" }
$config = Get-Content -Raw repomix.config.json | ConvertFrom-Json
$scope = $config.include -join ", "
$stamp = [DateTimeOffset]::UtcNow.ToString("o")
$header = "Source Git commit $sha | Generated UTC $stamp | Working tree $state | Included scope $scope | Compression $($config.output.compress)"
.repomix/tools/node_modules/.bin/repomix.cmd --header-text $header
if ($LASTEXITCODE) { throw "Snapshot failed" }
```

The config selects v2 code, synthetic fixtures, gate tests, the guard and project metadata. Review the allowlist when adding modules. Keep private data, archives, generated evidence, legacy code, binaries, caches and environments excluded.

Baseline at source `65072882786acd95bfc5529d38c5e095dc817a5e` with Repomix 1.19.0 and o200k_base. Both Markdown packs included the same 22 files and commit header. Switching only compression reduced 18,617 tokens to 9,249, saving 9,368 (50.3%).
