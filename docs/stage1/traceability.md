# FZ1 Stage 1 requirement-to-test mapping

|Requirement|Executed tests|Expected observation|
|---|---|---|
|RQ01/02/24 AT01/02/24 G4|test_offline, test_lifetime, test_startup_failure, test_interrupt_after_acquisition, test_missing_release_control|Offline, one release per acquisition, no owner tasks, missing release detected|
|RQ07/08/16 AT07/08/16 V04|test_queries, test_partial_and_revocation, test_age, test_event_and_receipt_independent, X02/X08|Current grants, exact identity, strict age and skew, immutable arrival|
|RQ17/18 AT17/18 V13|test_exact, test_invalid, test_history|Rational agreement, half-even display, finalized coverage and explicit gaps|
|RQ20 AT20 V04/V19/V22 G3|test_three_frontiers, test_suffix_invariance_against_latest_only_control, test_chain_denial, X01/X07|Three checkpoints, stable prefixes, numeric revision order, no resurrection|
|RQ21 AT21 T14|test_corruption|Pinned manifest, validated segments, no partial publication|
|RQ25 AT25|Stage 0 workflow matrix|Frozen lock, five original probes, no skips, lint, types, audit|

The comparison oracle uses fixed published values and offsets. The numerical oracle uses independent rational inputs. Portfolio valuation, transport, live providers and writers have separate gates.

All rows use the synthetic fixture profile and the revision, operating systems, digests and outcomes in [acceptance](acceptance.md). The Stage 1 implementation owns these checks. No open gate blockers were observed.

- X01 appends a deletion or an out-of-horizon correction to B1. Both preserve earlier decisions. X02 independently changes first-arrival skew and epoch. The revision-time-only control preserves eligibility.
- X07 uses a contiguous stream through offset 10. The winner fails quality, and offset 9 cannot replace it. X08 adds an overlapping mapping only at the later frontier.
- The integrity suite tests both untrusted bytes and structurally invalid content with recomputed digests. The resource suite checks actual file closure and detects an omitted close before explicitly releasing the test handle.
