from copy import deepcopy
from dataclasses import replace

import pytest

from evaluation.tae import oracle, strategies
from evaluation.tae.schema import cases, journal_for
from evaluation.tae.score import Script, conclude, record_call, score
from evaluation.tae.strategies import Strategy, execute
from mcp_crypto.domain.quality import Checkpoint
from mcp_crypto.domain.replay import CandleRow, Entry, QuoteRow
from mcp_crypto.runtime.config import LocalGrants

CASES = {c.task.task_id: c for c in cases()}


def measure(key: str, mode: Strategy) -> tuple[bool, tuple[str, ...]]:
    case = CASES[key]
    task = case.task
    expected = oracle.evaluate(case.dataset, task.model_dump())
    evidence, payload = execute(case, mode, LocalGrants())
    call = record_call(case, task.tool, task.intent, 0, payload, 1, evidence)
    answer = conclude(Script(case.prompt, task.tool, task.intent, task.requested_fact), payload)
    _, metrics = score(case, call, expected, answer)
    return metrics.point_in_time_correct, metrics.violations


def test_independent_axes() -> None:
    assert measure("L04", "overwrite") == (False, ())
    assert measure("C04", "overwrite") == (False, ("event_horizon",))
    assert measure("D01", "event_time") == (False, ("knowledge_frontier",))
    assert measure("R01", "overwrite") == (False, ("event_horizon", "knowledge_frontier"))
    assert measure("R03", "replay") == (True, ())
    assert measure("C05", "replay") == (True, ())


def test_wrong_conclusions_and_provenance() -> None:
    case = CASES["R02"]
    task = case.task
    expected = oracle.evaluate(case.dataset, task.model_dump())
    evidence, payload = execute(case, "replay", LocalGrants())
    call = record_call(case, task.tool, task.intent, 0, payload, 1, evidence)
    answer = conclude(Script(case.prompt, task.tool, task.intent, task.requested_fact), payload)
    _, bad = score(case, call, expected, answer.model_copy(update={"value": "198.02"}))
    assert not bad.conclusion_correct and bad.provenance_correct
    _, bad = score(case, call, expected, answer.model_copy(update={"evidence": ("3", "4")}))
    assert bad.conclusion_correct and not bad.point_in_time_correct
    _, bad = score(case, call, expected, answer.model_copy(update={"checkpoint": "R01"}))
    assert not bad.checkpoint_correct and not bad.point_in_time_correct
    _, bad = score(case, call, expected, None)
    assert not bad.completed and not bad.point_in_time_correct
    bad_payload = deepcopy(payload)
    bad_payload["result"]["receipt"]["selected"][1]["observation_id"] = "v4"
    _, bad = score(case, call.model_copy(update={"result": bad_payload}), expected, answer)
    assert bad.value_correct and not bad.provenance_correct
    bad_payload = deepcopy(payload)
    bad_payload["result"]["receipt"]["frontier_offset"] = "4"
    _, bad = score(case, call.model_copy(update={"result": bad_payload}), expected, answer)
    assert not bad.checkpoint_correct


def test_equal_value_and_changed_suffix() -> None:
    case = CASES["L05"]
    dataset = deepcopy(case.dataset)
    dataset["rows"][-1]["value"]["price"] = "101"
    changed = replace(case, dataset=dataset, journal=journal_for(dataset))
    task = changed.task
    expected = oracle.evaluate(dataset, task.model_dump())
    evidence, payload = execute(changed, "event_time", LocalGrants())
    call = record_call(changed, task.tool, task.intent, 0, payload, 1, evidence)
    answer = conclude(Script(case.prompt, task.tool, task.intent, task.requested_fact), payload)
    _, result = score(changed, call, expected, answer)
    assert result.conclusion_correct and not result.provenance_correct
    assert result.violations == ("knowledge_frontier",)


def test_canonical_defaults_and_rejection() -> None:
    case = CASES["L04"]
    task = case.task
    args = {"venue": "A", "market": {"base_id": "BTC", "quote_id": "USD"}, "metric": "bid"}
    evidence, payload = execute(case, "replay", LocalGrants())
    call = record_call(case, task.tool, args, 0, payload, 1, evidence)
    answer = conclude(Script(case.prompt, task.tool, args, task.requested_fact), payload)
    _, result = score(case, call, evidence.outcome, answer)
    assert result.point_in_time_correct
    failed = record_call(case, task.tool, args, 0, None, 0, None, "timeout")
    _, result = score(case, failed, evidence.outcome, None)
    assert not result.completed and not result.tool_correct and not result.correct_abstention


def test_mutated_receipt_alignment(monkeypatch: pytest.MonkeyPatch) -> None:
    from mcp_crypto.domain.quality import Observation

    def revised_clock(rows: tuple[Observation, ...]) -> str | None:
        return (
            "skew"
            if abs((rows[0].revision_observed_at - rows[1].revision_observed_at).total_seconds())
            > 2
            else None
        )

    monkeypatch.setattr(strategies, "alignment", revised_clock)
    assert measure("R04", "event_time") == (False, ())
    assert measure("R04", "replay") == (True, ())


def test_mutated_tie_order(monkeypatch: pytest.MonkeyPatch) -> None:
    case = CASES["L05"]
    dataset = deepcopy(case.dataset)
    dataset["checkpoints"][0]["frontier_offset"] = "5"
    changed = replace(case, dataset=dataset, journal=journal_for(dataset))
    expected = oracle.evaluate(dataset, case.task.model_dump())
    assert expected.selected == ("5",)
    assert execute(changed, "event_time", LocalGrants())[0].outcome == expected
    original = strategies._event_time

    def reverse_tie(rows: tuple[Entry, ...], cp: Checkpoint) -> list[QuoteRow | CandleRow]:
        return [row for row in original(rows, cp) if row.offset != 5]

    monkeypatch.setattr(strategies, "_event_time", reverse_tie)
    assert execute(changed, "event_time", LocalGrants())[0].outcome.selected == ("4",)


@pytest.mark.parametrize(
    ("key", "mode"),
    [
        ("L01", "event_time"),
        ("R02", "overwrite"),
        ("C04", "overwrite"),
        ("C02", "event_time"),
        ("D01", "event_time"),
    ],
)
def test_negative_control_evidence(key: str, mode: Strategy) -> None:
    assert measure(key, "replay") == (True, ())
    assert not measure(key, mode)[0]


def test_mutated_finality(monkeypatch: pytest.MonkeyPatch) -> None:
    original = strategies._event_time

    def prematurely_finalize(rows: tuple[Entry, ...], cp: Checkpoint) -> list[QuoteRow | CandleRow]:
        result = original(rows, cp)
        return [
            r.model_copy(update={"value": r.value.model_copy(update={"finalized": True})})
            if isinstance(r, CandleRow)
            else r
            for r in result
        ]

    monkeypatch.setattr(strategies, "_event_time", prematurely_finalize)
    assert measure("C01", "event_time") == (False, ("unfinalized",))


def test_future_timestamp_in_wire_payload() -> None:
    case = CASES["R02"]
    task = case.task
    evidence, payload = execute(case, "replay", LocalGrants())
    payload["result"]["data"]["high"]["event_at"] = "2026-01-01T12:00:08Z"
    call = record_call(case, task.tool, task.intent, 0, payload, 1, evidence)
    answer = conclude(Script(case.prompt, task.tool, task.intent, task.requested_fact), payload)
    _, result = score(case, call, evidence.outcome, answer)
    assert result.conclusion_correct and not result.point_in_time_correct
    assert result.violations == ("event_horizon",)
