# TAE-2 handoff · authorization required

Start from the [TAE-1 acceptance](acceptance.md), [design](design.md) and [task catalogue](tasks.md). Check v2/stage-0, the two evaluation seals, the frozen lock and production manifest. Preserve all 156 existing tests and the isolated TAE tests. Stage 3 is paused, G7 blocked and G8 open.

TAE-1 implements the canonical single-intent reads. Use evaluation.tae.schema.cases for task data, oracle.evaluate for independent outcomes and strategies.read for a paired decision. The two baseline selectors are evaluation-only. The replay arm uses the production service. Keep Case.prompt as the sole question input. Use expectations only in the verifier. Never expose private dependencies or raw datasets.

After approval, implement the following in the isolated evaluation package.

1. Build a bounded dispatcher with the three approved tool schemas. Extend check_scope to cover actual caller arguments, target and grants before any read. Reject unsupported tools and invalid labels separately. Keep the explicit F01–F04 comparison requirement and implicit F05 ticker default. Treat a rejected attempt as distinct from exposure. Do not report this harness restriction as production security.
2. Preserve complete approved tool projections, including negative decisions, selected rows and candle coverage. The current Read is an internal outcome and provenance record. Separate visible evidence from private causal offsets. Verify suffix sensitivity for absences and revisions. A full scan alone is not leakage.
3. Score first call, eventual selection, exposure, numeric agreement, grounded correctness, abstention and repeat hashes independently. Include malformed, missing and failed calls in denominators as specified. Keep correlated F cases together in interpretation.
4. Run the scripted matrix twice with 90 assigned units per run. Require exact replay agreement, zero reference leakage, identical canonical hashes and detection of the specified controls. Add adversarial transcripts and isolated mutations for horizon, frontier, arrival, finality and offset order. Keep explicit evaluation discovery outside server CI.
5. Record results and limitations. No model access is part of TAE-2. TAE-3, live work and release decisions each require separate authorization.
