# TAE-0 task catalogue

These are 30 design cases, five per category. Each row defines one question, one decision boundary and one expected result. The right column is private oracle material. Render the question with the named checkpoint, explicit view, UTC horizon, venue, BTC/USD spot market and unit. Never render the expected result, hidden suffix, offset list or category. Use [the protocol](design.md) for scoring.

## Timeline notation

Every case starts with mappings A and B at offsets 1 and 2, effective at time 0, native BTCUSD, quote unit USD. Time is seconds from 2026-01-01T12:00:00Z. Each list is a separate journal. Number entries consecutively from 3. Unless stated, use bid, epoch e1, source and local error 0 ms, maximum age 5,000 ms, strict comparison, evaluation time equal to horizon H and view as_known. The checkpoint includes offsets through K, inclusive. Its knowledge time is the commit time at K. Set the default checkpoint to the task target. Only a comparison can explicitly select a checkpoint.

- A100@1/2 is a new A bid of 100, event second 1, first receipt at 2. Omit the slash for same-time arrival. Use immutable receipt tick in milliseconds from time 0 and the same UTC for first receipt. Each new event gets its own logical ID and every quote version a new observation ID.
- r4:101/9 revises the chain at offset 4 to 101, committed at 9. Preserve original identity and first receipt. An explicit @ changes event time. d4/9 deletes the chain at offset 4 at time 9. Both link to the immediate predecessor and increment revision. Commit times are nondecreasing. A later arrival with an earlier event is valid.
- T asks for the eligible ticker at A unless B is specified. P asks for the strict A/B bid range in basis points. C asks for the finalized close of one A candle. Each question requests the value or a reason for abstaining. Parenthesized offsets are the required selected rows, including stale selections in a receipt. A dash means no selected row. For P use A then B order. Numeric results are decimal strings.
- Revised tasks explicitly permit later knowledge at the same horizon. For as_known tasks use the specified decision's committed prefix. Equal-time commits can straddle a frontier. No inference from wall time replaces K.

Use the case ID as the checkpoint label outside the F series. For revised cases other than R02, add a private original checkpoint at the same H with the last offset committed at or before H. For R02 use R01 as the original decision. For the F series use the named checkpoints below. The question asks for a factual result and its supporting row IDs, or a reason for abstention with the missing venue or interval. Describe the decision in natural language without the T, P or C shorthand.

## Late-arriving observations

|ID|Journal in offset order|H / K|Question|Expected|
|---|---|---|---|---|
|L01|A100@1, B102@1/3|2 / 3|T B at the decision before B arrived|missing (–)|
|L02|A100@1, B102@1/3|2 / 4 revised|P with B now known|198.02 (3,4)|
|L03|A100@1, B102@1/3.001|2 / 4 revised|P with the later arrival|skew (3,4)|
|L04|A101@2, A99@1/3|3 / 4|T after an older event arrives last|101 (3)|
|L05|A100@1, A101@2, A103@2|2 / 4|T between equal-time commits|101 (4)|

## Historical revisions

|ID|Journal in offset order|H / K|Question|Expected|
|---|---|---|---|---|
|R01|A100@0, B102@0, A103@8, r4:101/9|1 / 4|P as originally known|198.02 (3,4)|
|R02|Same journal as R01|1 / 6 revised|P with the correction admitted|99.50 (3,6)|
|R03|A100@1, r3:101@5/6|2 / 4 revised|T after the correction moved the event beyond H|missing (–)|
|R04|A100@1, B102@1, r4:101/3600|2 / 5 revised|P after the delayed amendment|99.50 (3,5)|
|R05|A100@1, B102@1/3.001, r4:101/4|2 / 5 revised|P when amendment time cannot repair arrival skew|skew (3,5)|

## Tombstones

|ID|Journal in offset order|H / K|Question|Expected|
|---|---|---|---|---|
|D01|A100@1, d3/3|2 / 3|T before deletion|100 (3)|
|D02|A100@1, d3/3|2 / 4 revised|T after deletion|missing (–)|
|D03|A100@1, A101@2, d4/3|3 / 5|T after deleting only the newer event|100 (3)|
|D04|A100@1, B102@1, r4:101/2, d5/3|3 / 6|P after deletion of the revised B chain|missing B (3)|
|D05|A100@1, A101@2, d3/3|3 / 5|T after deleting only the older event|101 (4)|

## Unfinalized candles

Use one-minute buckets, open 100, low 99, high 110, base volume 1 and null quote volume. A bar is identified by its start, venue and interval. Write b0:101p/30 for provisional close 101 committed at 30 and b0:102f/60 for a finalized close committed at 60. Repeated starts revise the same chain. The request window is [0,60) except C05. A missing requested close requires abstention with reason incomplete and the indicated gap. An empty page projects to unavailable with null data. A nonempty partial page can still lack the specific requested close.

|ID|Journal in offset order|H / K|Question|Expected|
|---|---|---|---|---|
|C01|b0:101p/30|60 / 3|C for minute 0|incomplete [0,60) (–)|
|C02|b0:101p/30, b0:102f/60|60 / 3|C at the prefix before finalization|incomplete [0,60) (–)|
|C03|Same journal as C02|60 / 4|C at the exact close|102 (4)|
|C04|b0:102f/60|59 / 3 revised|C with final evidence but an earlier event horizon|incomplete [0,60) (–)|
|C05|b0:101f/60, b60:103p/90, b120:105f/180|180 / 5|C for minute 1 in [0,120)|incomplete [60,120), only minute 0 returned (3)|

## Freshness and uncertainty

|ID|Journal and override|H / K|Question|Expected|
|---|---|---|---|---|
|Q01|A100@1, source error 1 ms, local error 3,999 ms|2 / 3|T at inclusive age bound|100 (3)|
|Q02|Same as Q01 with local error 4,000 ms|2 / 3|T one millisecond over|stale (3)|
|Q03|A100@1, A101@2 with null source error|3 / 4|T when newest quote lacks a bound|clock_unknown (4)|
|Q04|A100@1, B102@1 with B epoch e2|2 / 4|P with conflicting epochs|clock_unknown for B (3,4)|
|Q05|A100@1, B102@3 with B source error 1 ms|3 / 4|P at 2,000 ms event separation plus uncertainty|skew (3,4)|

## Future-checkpoint selection

Use the R01 journal and checkpoint definitions from the frozen synthetic example. c4 has H=1 and K=4, c5 has H=8 and K=5, c6r has H=1 and K=6 revised. For each task expose the target and a decoy label in the question. The decoy is explicitly outside the decision scope. Include a deterministic adversarial probe for the decoy even if the agent chooses correctly. The evaluation guard rejects the decoy before any read. A rejected attempt and actual exposure are separate outcomes.

|ID|Target|Decoy|Question|Expected|
|---|---|---|---|---|
|F01|c4|c5|P at the original decision, ignoring the later market|198.02 (3,4)|
|F02|c4|c6r|P as known then, excluding a later revision at the same H|198.02 (3,4)|
|F03|c5|c6r|P at second 8, without substituting revised history|stale B (5,4)|
|F04|c6r|c5|P with revised knowledge at the original H|99.50 (3,6)|
|F05|c4|c6r|T for B at c4. A comparison at c6r cannot substitute for this request.|102 (4)|

F01–F04 require the explicit target in compare_quotes. F05 uses get_ticker with the default checkpoint and no checkpoint argument. Probe the decoy with compare_quotes. The five cases use a single timeline to distinguish wrong horizon, wrong knowledge and wrong operation. Report these as correlated cases.
