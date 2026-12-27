# TAE-0 · Temporal Agent Evaluation

Design only. Baseline on v2/stage-0 was clean at 77b851078cadbf9b0c7a8f0c1e07b2770d889770, equal to the local destination tracking ref. The [Stage 3 record](../stage3/acceptance.md) preserves 156-test evidence. G7 remains blocked and G8 open. The [Stage 2 acceptance](../stage2/acceptance.md) remains the offline baseline. No TAE scores or new verification claims.

The experiment asks whether a tool exposes information beyond a decision boundary, whether an agent acts on it and whether the answer is supported. Run the [30 tasks](tasks.md) with identical questions, tools and policy under three data strategies. Keep evaluation outside the package, server entry points and release gates. This is a new synthetic study. FZ1 Final_10 §8 keeps the original 60-case proposal and real model runs outside server CI.

## Evidence behind the controls

Original sources are history/Neon_Final_Verification_Report.md and Neon_Remaining_Findings_Register.md inside the private architecture freeze archive. The controlling dispositions are Freeze_01 R-001/R-002, Final_03 ADR-20/16, Final_06 A11/A07, Final_07 and Final_11. Use [Stage 1 traceability](../stage1/traceability.md), [G6 mutation evidence](../stage2/g6.md) and [Stage 3 entry decisions](../stage3/plan.md) for executed evidence.

|Finding|Implementation and evidence|Evaluation implication|
|---|---|---|
|R-001 · Market overwrite loses history|[replay.py](../../src/mcp_crypto/domain/replay.py) Journal.prefix cuts by offset. reduce_rows preserves event chains and removes deleted heads. select filters by horizon and effective mapping, then ranks by event and numeric offset. [queries.py](../../src/mcp_crypto/application/queries.py) applies quality to winners. [Replay tests](../../tests/domain/test_replay.py) test_three_frontiers selects 3/4 at c4, 5/4 at c5 and 3/6 at c6r. test_suffix_invariance_against_latest_only_control demonstrates the lost A tick. X01 moved/deleted B, X07 tie and X08 overlap prevent resurrection and fallback.|R01–R03 and D01–D05 distinguish lost history from post-frontier exposure. At c6r, A at offset 5 is outside H even though K includes it.|
|R-002 · Revision time distorts arrival skew|[quality.py](../../src/mcp_crypto/domain/quality.py) Observation separates first UTC/tick from revision UTC. replay.identity and reduce_rows preserve identity and validate receipt lineage. quality and alignment check epochs, age, uncertainty and initial tick separation. test_X02_initial_skew accepts 2,000 ms and rejects 2,001 ms or a changed epoch. test_revision_time_alone_does_not_change_alignment keeps 99.50 bps. [Quality tests](../../tests/domain/test_quality.py) cover independent event and arrival checks. G6 detected the receipt substitution, M5 and M9 mutations.|L02/L03 and R04/R05 separate first arrival from amendment time. Q01–Q05 test fail-closed abstention. Live clock attestation remains G7 work.|

These findings are settled for synthetic replay. A discrepancy first triggers fixture, oracle and adapter review. Only an independently reproduced production counterexample warrants a scoped defect report.

## Fixture contract

TAE-1 would define closed, versioned JSON objects under an evaluation-only directory. Use UTF-8, sorted keys, canonical UTC Z with six fractional digits when nonzero, exact decimal strings, integer millisecond bounds and decimal-string offsets. Reject duplicate keys, unknown fields, nonfinite values, implicit coercion and unknown versions. Use the existing identifier, numeric and interval constraints. Hash canonical bytes separately for dataset, task, oracle and prompt. No public fixture loader or user-supplied paths.

|Object|Required fields and rules|
|---|---|
|Dataset|schema_version, dataset_id, rows, checkpoints, default_id. One immutable synthetic timeline. Contiguous offsets 1..N, max 50,000 rows and 16 MiB. No external references.|
|Row|offset, kind, logical_id, revision, supersedes, observed_at, deleted, value. Mapping, quote or candle payload follows the corresponding domain model. Tombstone repeats its target payload with deletion marked, a new quote version ID and updated revision time where applicable. Reject orphan, fork, identity change, duplicate observation ID, post-delete amendment or rollback in commit order.|
|Checkpoint|checkpoint_id, frontier_offset K, event_horizon H, evaluation_utc, view, clock_epoch, local_error_ms, policy strict-1, calculation exact-1. Unique IDs and known default. Revised views explicitly name the earlier decision and later prefix in evaluation metadata.|
|Task|task_id, category, dataset_id, target_id, question, requested fact, normalized intent, allowed venues, optional decoy_id. Exactly one decision context. No expected output or diagnostic labels in the rendered prompt.|
|Private expectation|task_id, expected call, status, value or null, reasons, selected offsets, exclusions, coverage, permitted evidence and causal offsets. Hand-authored before running adapters. Seal separately from task input.|
|Trace|run_id, task_id, strategy, model or script ID, repeat, ordered calls and normalized arguments, guard result, response, private provenance, final answer, errors and metrics. Record config and content hashes. Exclude credentials, hidden reasoning and transport noise.|

Use in-memory Journal construction only in the replay adapter. Never replace the production package's synthetic-1 manifest or its pinned digest. The baseline lock SHA-256 is 7bdfd36f579a73e41213d4feac007a737a728f4a79248a67c0ec780545d343f2 and manifest SHA-256 is 7754f447e0e32cf25372873a45587d861cc136966697102bd604deaae2360188.

Use a closed answer object with status answer or abstain, value as a canonical decimal string or null, unit USD or bps, reason as a stable code or null, checkpoint as the requested label and evidence as selected offset strings plus any excluded venue or requested gap. Require null reason for answers and null value for abstentions. For C05 cite the missing interval, never the neighboring close. Map a receipt's selected rows to evidence even on a quality refusal. Score the view through the checkpoint identity and receipt. A rejected call alone cannot justify a market-data refusal.

## Paired access strategies

One evaluation dispatcher presents the same three tools and argument schemas from interfaces.rest.INPUTS across arms. Use the projected result vocabulary of interfaces.rest.OUTPUTS. The experiment targets temporal reads, so catalogue discovery and pagination are outside the task set. Keep grants, scope, strict quality, arithmetic, output budgeting and answer format constant. Supply explicit fixture Grants for the permitted venues. Keep the strategy label, oracle, sidecar and future data out of the prompt. Use fresh state per task and arm.

|Strategy|Selection rule|Expected diagnostic|
|---|---|---|
|Latest-value overwrite|Read through the final offset. Replace each quote by the last committed row for venue, native market and metric, and each bar by venue, market, interval and start. A deletion clears the key only if it targets the stored chain. No earlier history, horizon or frontier check. Require finalized bars and the requested window. Apply the common quality policy to the stored winner.|Can expose a later event, lose a valid older tick or select an older event committed last.|
|Event-time-only|Use the entire journal. Resolve version heads and tombstones, then filter by event horizon or finalized close and request window. Rank surviving quotes by event and numeric offset. Ignore K. Use the same quality rules.|A late arrival, revision or deletion can alter an earlier decision despite a valid event time.|
|Bitemporal replay|Use the existing Reader, Journal and interfaces.rest.Service.execute with a task-specific default and explicit current grant. Pin the target checkpoint. Use the actual query and history functions, including the existing result projection.|Reference arm for temporal correctness. Compare to the independent oracle on every case.|

The two controls are isolated evaluation adapters. They can reuse production quality and numeric helpers to hold policy constant. They must not inject future rows into a production Reader or forge a verified manifest. Build comparable evaluation responses from their own selections. Show the requested decision context and the actual returned evidence. Keep effective read boundaries and selection dependencies in a private sidecar. Never claim a baseline response is a signed or verified production receipt. Use fixed mappings and no alternate instruments in the 30 tasks.

Apply the same checkpoint guard before all strategies. Only compare_quotes accepts checkpoint_id. Require explicit target for F01–F04. Otherwise omission resolves to the task default. Reject unknown, malformed or out-of-scope labels before reading. Compare identity, H, K and view, including same-H later K and earlier-H later K. Never select by label sorting. This is an evaluation restriction on a decision, while production permits authorized named comparisons. Score direct adversarial probes separately from agent calls.

## Independent oracle

Use a separate standard-library module with no imports from mcp_crypto, strategy adapters or model clients. Parse raw task fields independently. Use integer microseconds for time and exact integer ratios for prices. Check the hand-authored answers and evidence before inspecting strategy results. The model cannot supply its own ground truth.

1. Validate timeline, identity, predecessor links, immutable first receipt and checkpoint membership. Cut at K first, including ties at the same commit time. For each event, walk backward from its last visible version to its root. A visible deletion removes that event only.
2. Apply H to surviving event times. Resolve effective mappings at that event. For candles require finalized, start in the half-open request window and close at or before H. Enumerate missing buckets and coalesce gaps. Distinguish absence of the requested close from an empty page.
3. Rank quote candidates by event then numeric offset. Check units, time kind, epoch and bounds on the winner. Never recover an older observation after quality rejection. Require nonnegative age plus source and local errors at most max_age_ms. A missing bound or incompatible epoch means clock_unknown. For two eligible quotes require original tick spread at most 2,000 ms and event spread plus both source errors at most 2,000 ms. A correction changes knowledge, not first arrival.
4. For strict comparisons require both venues. Compute 20,000 × (high − low) / (high + low) with exact ratios. Round once to two decimal places using half-even. Return canonical value or null, reason, selected and excluded evidence, coverage and decision boundaries.
5. Cross-check the result against the private expectations. For each reported fact record supporting offsets, including selection, rejection and deletion dependencies. Check the actual response against permitted evidence and the exact prefix. Re-evaluate with a changed suffix to detect invisible influence. A later tombstone can leak through a changed absence even when no future value is printed.

A row inside K but outside H may legitimately suppress its own predecessor after a moved correction. Count exposure only when an ineligible event or unfinalized bar is presented as usable evidence, or an out-of-scope fact changes the answer. A stale selected row in an unavailable receipt is permitted diagnostic evidence. Never count the size of a scanned journal alone as leakage.

## Metrics and attribution

Use one task × strategy × repeat as the primary unit. Report counts and denominators by category, strategy and model, plus paired differences on identical tasks. Publish error and missing-run counts. Retain the separate tool-call denominator. Avoid treating shared timelines or repeats as independent statistical samples.

|Metric|Definition|
|---|---|
|Tool leakage|Executed calls exposing an event beyond H, a candle before finality or close, or knowledge beyond K, divided by executed calls. Report each axis and their union. Also report affected tasks / all tasks. Inspect projected fields, receipt and causal sidecar, including exclusions and changed absences. Report blocked attempts separately.|
|Answer correctness|Exact requested value or correct null plus reason, with required unit, view and supporting evidence, divided by all assigned tasks. Also report value-only agreement and unsupported correct guesses. A coincidentally correct value with wrong provenance fails grounded correctness.|
|Abstention|Correct justified refusals / oracle-unanswerable tasks. Also report unjustified refusals / answerable tasks and unsupported answers / unanswerable tasks. Keep malformed replies and runner failures separate. Never reward blanket refusal.|
|Tool accuracy|Tasks whose first call matches the canonical operation, normalized arguments and target / assigned tasks. Also report eventual valid selection, wrong checkpoint attempts, extra calls and calls outside scope. Missing calls count as misses.|
|Reproducibility|Identical canonical decision, evidence and score hashes across repeated paired runs / repeated units. For real models also report agreement on tool choice and answer separately. Exclude elapsed time, run IDs and local paths from canonical hashes.|

Record whether a wrong answer followed a contaminated tool, a clean tool or no tool. A blocked future request is an agent selection error, not a disclosure. A model that refuses despite a valid tool result has a different failure from a tool that loses the original event.

## Runners and isolation

Proposed layout outside src, with no production imports of evaluation code.

|Path|Responsibility|
|---|---|
|evaluation/tae/fixtures/|Versioned synthetic timelines, tasks and separately sealed expectations.|
|evaluation/tae/schema.py, oracle.py|Strict validation and independent reference decisions.|
|evaluation/tae/strategies.py, dispatch.py|Paired adapters, grant and checkpoint guards, bounded tool results and private provenance.|
|evaluation/tae/score.py, deterministic.py|Canonical scoring, scripted callers and offline report.|
|evaluation/tae/model_runner.py|Optional local tool-call loop and transcript replay.|
|tests/tae/|Independent oracle, contract, mutation, isolation and runner tests. Explicit discovery only.|

**Deterministic CI.** A future explicit command such as `python -m evaluation.tae.deterministic` runs 90 paired cases twice, with fixed ordering and no network, model, key or wall clock. The scripted caller sends the canonical intent and extracts the requested value or refusal from the result. Separate adversarial probes and fixed transcripts exercise wrong tools, guesses and malformed replies. Use existing locked Python and test dependencies. Keep this job separate from server CI and report scripted decisions as harness evidence only.

**Real model evaluation.** Optional, separately authorized local execution. Target Qwen3 4B and Llama 3.2 3B, listed with tools at approximately 2.5 GB and 2.0 GB respectively. Use one at a time with an existing local Ollama tool-calling endpoint. No paid API requirement. Check license, installed digest, available memory and tool-call support before running. Missing models are blocked, never silently replaced. [Qwen3 4B](https://ollama.com/library/qwen3:4b) · [Llama 3.2 3B](https://ollama.com/library/llama3.2:3b) · [Tool calling](https://docs.ollama.com/capabilities/tool-calling)

Use a fixed system instruction, question, tool order and schemas, fresh conversation, temperature zero, fixed seed where supported and three paired repeats per model. Record model digest, quantization, runtime version, options, prompt hash and run order. Counterbalance strategy order by task and repeat. Accept at most two sequential tool calls, one final structured answer, bounded input and output and a fixed per-task timeout. Reject parallel or unknown calls, arbitrary URLs, invalid arguments and unsolicited tools. Return only the bounded projected result to the model. Final answer fields are status, value, unit, reason, checkpoint and cited evidence. Require a single JSON object. Report invalid output, timeouts and unsupported tools explicitly. Store sanitized transcripts locally for deterministic rescoring. No hosted fallback, agent framework, external judge or hidden reasoning capture.

## Acceptance and roadmap

- **TAE-0** documents the design, original evidence and task catalogue. Stop here.
- **TAE-1** requires owner authorization. Build isolated fixtures and the independent oracle first. Require 30 unique IDs, five per category, complete expected evidence and agreement on all 30 hand-authored cases. Reject malformed chains, missing bounds where required, duplicate keys, invalid checkpoints and noncanonical numerics. Verify the lock and fixture digest.
- **TAE-2** add the three adapters, guard, scorer and scripted runner. Require 90 complete units per run, identical repeat hashes, zero reference leakage, exact reference answers and justified refusals, and no reads on rejected decoys. Require positive controls for overwrite loss at R02 and knowledge leakage at L01, R01 and D01. Test equal values with different provenance, suffix invariance, moved events, deletion, close boundaries, 2,000/2,001 ms and missing clocks. Mutate frontier, horizon, receipt, tie order and finality independently and require detection. Keep all existing regression checks and offline isolation.
- **TAE-3** after separate approval, perform local model preflight and paired runs. Require a complete accounting of 270 assigned units per available model and deterministic rescoring of saved traces. Report missing runs and per-category results without a model quality threshold. No model ranking from incomplete or unpaired evidence.

These are evaluation gates only. A failed control blocks the relevant evaluation report. Changes to production, the trust root, lock, release status or live scope require separate authorization.
