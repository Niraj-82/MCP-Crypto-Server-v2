import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

import pytest

from evaluation.tae.oracle import evaluate, micros, spread
from evaluation.tae.schema import Case, cases, decode, expectations, journal_for
from evaluation.tae.strategies import read

CASES = {c.task.task_id: c for c in cases()}
GOLD = {key: (outcome, entry) for key, outcome, entry in expectations()}


def test_catalogue() -> None:
    assert len(CASES) == len(GOLD) == 30
    assert CASES.keys() == GOLD.keys()
    assert sorted(Counter(c.task.category for c in CASES.values()).values()) == [5] * 6
    catalogue = Path("docs/tae/tasks.md").read_text(encoding="utf8")
    assert all(f"|{key}|" in catalogue for key in CASES)
    assert len({c.prompt for c in CASES.values()}) == 30
    # F01â€“F05 are correlated views over one timeline, with per-task defaults.
    future = [c for c in CASES.values() if c.task.decoy_id]
    assert len(future) == 5
    assert all(c.journal.rows == future[0].journal.rows for c in future)
    assert all(c.journal.checkpoints == future[0].journal.checkpoints for c in future)
    assert [(c.task.target_id, c.task.decoy_id) for c in future] == [
        ("c4", "c5"),
        ("c4", "c6r"),
        ("c5", "c6r"),
        ("c6r", "c5"),
        ("c4", "c6r"),
    ]


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_oracle_and_reference(case: Case) -> None:
    task = case.task
    expected, private = GOLD[task.task_id]
    assert private["expected_call"] == {"tool": task.tool, "arguments": task.intent}
    assert evaluate(case.dataset, task.model_dump()) == expected
    actual = read(case, "replay")
    assert actual.outcome == expected
    cp = case.journal.checkpoint()
    assert actual.frontier == cp.frontier_offset
    assert all(int(i) <= actual.frontier for i in private["causal_offsets"])
    assert actual.dependencies == tuple(sorted(int(n) for n in private["causal_offsets"]))
    assert set(expected.selected) <= set(private["causal_offsets"])
    assert task.target_id in case.prompt and cp.view in case.prompt
    assert cp.event_horizon.isoformat().replace("+00:00", "Z") in case.prompt
    assert not any(
        label in case.prompt
        for label in (
            "oracle",
            "expected",
            "offset",
            "frontier",
            "observation_id",
            "causal_offsets",
            "strategy",
            task.category,
        )
    )
    assert not any(v in case.prompt for v in expected.observation_ids)
    if expected.value is not None:
        assert expected.value not in case.prompt
    if task.decoy_id:
        assert task.decoy_id in case.prompt
    assert all(
        token not in case.prompt for token in ("198.02", "99.50", "clock_unknown", "incomplete")
    )
    assert all(
        row["value"].get("price", "") not in case.prompt
        for row in case.dataset["rows"][cp.frontier_offset :]
        if row["kind"] == "quote"
    )


def test_precision() -> None:
    assert spread("100", "102") == "198.02"
    assert spread("101", "100") == "99.50"
    assert spread("3999999", "4000001") == "0.00"
    assert spread("3999997", "4000003") == "0.02"
    assert spread("1.000000000000000001", "1.000000000000000002") == "0.00"
    assert micros("2026-01-01T12:00:03.001000Z") - micros("2026-01-01T12:00:03Z") == 1000


@pytest.mark.parametrize(
    "raw",
    [
        b'{"schema_version":1,"items":[],"items":[]}',
        b'{"schema_version":1,"items":[{"price":NaN}]}',
        b'{"schema_version":true,"items":[]}',
        b'{"schema_version":1,"items":[],"other":0}',
        b'{"schema_version":2,"items":[]}',
    ],
)
def test_closed_envelope(raw: bytes) -> None:
    with pytest.raises(ValueError):
        decode(raw)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("price", "01"),
        ("price", "1.0"),
        ("price", "1e2"),
        ("price", 1.0),
        ("price", "0"),
        ("price", "1" * 39),
        ("price", "0." + "1" * 19),
        ("fixture_error_ms", True),
        ("event_at", "2026-01-01T12:00:00.000Z"),
        ("event_at", "2026-01-01T12:00:00.1234567Z"),
        ("event_at", "2026-01-01T12:00:00+00:00"),
        ("initial_receipt_tick", 1),
        ("observation_id", "v3"),
        ("unit", "USDT"),
        ("unexpected", "field"),
    ],
)
def test_bad_observation(key: str, value: object) -> None:
    dataset = deepcopy(CASES["R02"].dataset)
    dataset["rows"][3]["value"][key] = value
    with pytest.raises(ValueError):
        journal_for(dataset)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("supersedes", "3"),
        ("supersedes", 4),
        ("revision", 3),
        ("offset", "06"),
        ("offset", 6),
        ("logical_id", "A1"),
        ("observed_at", "2026-01-01T12:00:01Z"),
        ("deleted", True),
    ],
)
def test_bad_chain(key: str, value: object) -> None:
    dataset = deepcopy(CASES["R02"].dataset)
    dataset["rows"][-1][key] = value
    with pytest.raises(ValueError):
        journal_for(dataset)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("frontier_offset", "7"),
        ("frontier_offset", "4"),
        ("original_id", None),
        ("original_id", "R02"),
        ("view", "as_known"),
        ("event_horizon", "2026-01-01T12:00:02Z"),
        ("evaluation_utc", "2026-01-01T12:00:02Z"),
        ("clock_epoch", "e2"),
    ],
)
def test_bad_checkpoint(key: str, value: object) -> None:
    dataset = deepcopy(CASES["R02"].dataset)
    dataset["checkpoints"][-1][key] = value
    with pytest.raises(ValueError):
        journal_for(dataset)


def test_tombstone_payload_and_post_deletion() -> None:
    dataset = deepcopy(CASES["D02"].dataset)
    dataset["rows"][-1]["value"]["price"] = "101"
    with pytest.raises(ValueError, match="tombstone payload"):
        journal_for(dataset)
    dataset = deepcopy(CASES["D02"].dataset)
    row = deepcopy(dataset["rows"][-1])
    row.update(offset="5", revision=3, supersedes="4", deleted=False)
    row["value"]["observation_id"] = "v5"
    dataset["rows"].append(row)
    with pytest.raises(ValueError):
        journal_for(dataset)


def test_seals_reject_changed_inputs_and_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evaluation.tae import schema

    for name in ("catalogue.json", "expectations.json"):
        raw = json.loads((schema.FIXTURES / name).read_text(encoding="utf8"))
        raw["items"][0]["extra"] = "unexpected"
        (tmp_path / name).write_text(json.dumps(raw), encoding="utf8")
    monkeypatch.setattr(schema, "FIXTURES", tmp_path)
    with pytest.raises(ValueError, match="seal mismatch"):
        cases()
    with pytest.raises(ValueError, match="seal mismatch"):
        list(expectations())


def test_oracle_rejects_inconsistent_time_and_identity() -> None:
    for field, value in (
        ("initial_receipt_tick", 1),
        ("clock_epoch", "e2"),
        ("venue", "A"),
        ("unit", "USDT"),
    ):
        case = CASES["R02"]
        dataset = deepcopy(case.dataset)
        dataset["rows"][-1]["value"][field] = value
        with pytest.raises(ValueError, match="changed identity"):
            evaluate(dataset, case.task.model_dump())
    case = CASES["R01"]
    dataset = deepcopy(case.dataset)
    dataset["checkpoints"][0]["frontier_offset"] = "6"
    with pytest.raises(ValueError, match="future knowledge"):
        evaluate(dataset, case.task.model_dump())


def test_no_observation_after_tombstone() -> None:
    case = CASES["D02"]
    dataset = deepcopy(case.dataset)
    bad = deepcopy(dataset["rows"][-1])
    bad.update(offset="5", revision=3, supersedes="4", deleted=False)
    bad["value"]["observation_id"] = "v5"
    dataset["rows"].append(bad)
    dataset["checkpoints"][-1]["frontier_offset"] = "5"
    with pytest.raises(ValueError, match="broken chain"):
        evaluate(dataset, case.task.model_dump())
