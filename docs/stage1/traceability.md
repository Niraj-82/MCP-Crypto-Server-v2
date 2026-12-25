# FZ1 Stage 1 verification plan

|Requirement|Evidence target|Expected observation|
|---|---|---|
|RQ01/02/24 AT01/02/24 G4|test_fixture, test_lifetime|Offline, one release per acquisition, no owner tasks, missing release detected|
|RQ07/08/16 AT07/08/16 V04|test_queries, test_quality, X02/X08|Current grants, exact identity, strict age and skew, immutable arrival|
|RQ17/18 AT17/18 V13|test_numbers, test_queries|Rational agreement, half-even display, finalized coverage and explicit gaps|
|RQ20 AT20 V04/V19/V22 G3|test_replay, X01/X07|Three checkpoints, stable prefixes, numeric revision order, no resurrection|
|RQ21 AT21 T14|test_fixture|Pinned manifest, validated segments, no partial publication|
|RQ25 AT25|Stage 0 workflow matrix|Frozen lock, five original probes, no skips, lint, types, audit|

The comparison oracle uses fixed published values and offsets. The numerical oracle uses independent rational inputs. Portfolio valuation, transport, live providers and writers have separate gates.
