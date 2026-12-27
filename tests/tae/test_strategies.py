import ast
import random
from copy import deepcopy
from dataclasses import asdict, replace
from datetime import timedelta
from pathlib import Path

import pytest

from evaluation.tae import oracle, schema, strategies
from evaluation.tae.schema import Case, cases, digest, journal_for
from evaluation.tae.strategies import Strategy, check_scope, read
from mcp_crypto.adapters.fixture import load
from mcp_crypto.domain.replay import CandleRow, Journal, QuoteRow
from mcp_crypto.interfaces.rest import Service
from mcp_crypto.runtime.config import MANIFEST_SHA256, ROOT

CASES = {c.task.task_id: c for c in cases()}
STRATEGIES: tuple[Strategy, ...] = ("overwrite", "event_time", "replay")


@pytest.mark.parametrize("case", CASES.values(), ids=CASES.keys())
def test_paired_inputs(case: Case) -> None:
    before = digest(case.dataset)
    assert before == case.journal.digest
    decisions = [read(case, mode) for mode in STRATEGIES]
    assert all(r.frontier == len(case.journal.rows) for r in decisions[:2])
    assert decisions[2].frontier == case.journal.checkpoint().frontier_offset
    assert digest(case.dataset) == before
    assert all(r.outcome.status in {"answer", "abstain"} for r in decisions)
    assert all(
        r.outcome.value is None if r.outcome.reason else r.outcome.value is not None
        for r in decisions
    )
    if case.task.task_id in {
        "L02",
        "L03",
        "R04",
        "R05",
        "D02",
        "D04",
        "D05",
        "C01",
        "C03",
        "C05",
        "Q01",
        "Q02",
        "Q03",
        "Q04",
        "Q05",
    }:
        assert all(r.outcome == decisions[2].outcome for r in decisions)


def test_temporal_controls() -> None:
    for key in ("L01", "L05", "R01", "D01", "C02", "F02", "F03", "F05"):
        case = CASES[key]
        reference = read(case, "replay")
        for mode in ("overwrite", "event_time"):
            result = read(case, mode)
            assert result.outcome != reference.outcome
            assert max(result.dependencies) > reference.frontier
    assert read(CASES["D01"], "event_time").outcome.selected == ()
    assert read(CASES["D01"], "event_time").dependencies == (3, 4)
    assert read(CASES["F03"], "event_time").outcome.reason == "stale"
    assert read(CASES["F03"], "event_time").outcome.selected == ("5", "6")
    assert read(CASES["F03"], "replay").outcome.selected == ("5", "4")
    for key in ("L04", "R02", "R03", "D03", "C04", "F04"):
        case = CASES[key]
        assert read(case, "event_time").outcome == read(case, "replay").outcome
        assert read(case, "overwrite").outcome != read(case, "replay").outcome
    assert read(CASES["R02"], "overwrite").outcome.excluded == (("A", "future"),)
    assert read(CASES["R02"], "event_time").outcome.value == "99.50"
    assert read(CASES["C04"], "overwrite").outcome.value == "102"
    assert read(CASES["D03"], "event_time").outcome.selected == ("3",)


def test_suffix_and_equal_value_controls() -> None:
    case = CASES["L05"]
    dataset = deepcopy(case.dataset)
    dataset["rows"][-1]["value"]["price"] = "101"
    changed = replace(case, dataset=dataset, journal=journal_for(dataset))
    baseline = read(changed, "event_time").outcome
    expected = read(changed, "replay").outcome
    assert baseline.value == expected.value == "101"
    assert baseline.selected == ("5",) and expected.selected == ("4",)
    assert baseline.observation_ids != expected.observation_ids
    assert (
        oracle.evaluate(dataset, case.task.model_dump()) == expected == read(case, "replay").outcome
    )
    for key in ("L01", "L05", "R01", "D01", "C02"):
        case = CASES[key]
        dataset = deepcopy(case.dataset)
        dataset["rows"] = dataset["rows"][: case.journal.checkpoint().frontier_offset]
        trimmed = replace(case, dataset=dataset, journal=journal_for(dataset))
        assert read(trimmed, "replay").outcome == read(case, "replay").outcome
        assert oracle.evaluate(dataset, case.task.model_dump()) == read(case, "replay").outcome
        assert read(trimmed, "event_time").outcome != read(case, "event_time").outcome


@pytest.mark.parametrize("mode", STRATEGIES)
def test_scope_before_read(mode: Strategy, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object) -> None:
        pytest.fail("read before guard")

    monkeypatch.setattr(Journal, "checkpoint", forbidden)
    for case in CASES.values():
        if not case.task.decoy_id:
            continue
        task = case.task
        with pytest.raises(ValueError, match="wrong_tool"):
            check_scope(task, "list_markets", None)
        with pytest.raises(ValueError, match="wrong_checkpoint"):
            check_scope(task, task.tool, task.decoy_id)
        if task.tool == "compare_quotes":
            with pytest.raises(ValueError, match="missing_checkpoint"):
                check_scope(task, task.tool, None)
        else:
            with pytest.raises(ValueError, match="wrong_tool"):
                check_scope(task, "compare_quotes", task.decoy_id)
        bad = task.model_copy(update={"intent": {**task.intent, "checkpoint_id": task.decoy_id}})
        with pytest.raises(ValueError, match="wrong_checkpoint"):
            read(replace(case, task=bad), mode)


def test_seeded_reproducibility() -> None:
    def run(seed: int) -> dict[str, str]:
        order = list(cases())
        random.Random(seed).shuffle(order)
        return {c.task.task_id: digest([asdict(read(c, m)) for m in STRATEGIES]) for c in order}

    assert run(42) == run(42) == run(17)


def test_trust_root_and_no_production_imports(monkeypatch: pytest.MonkeyPatch) -> None:
    from hashlib import sha256

    from mcp_crypto.adapters import fixture

    assert sha256((ROOT / "manifest.json").read_bytes()).hexdigest() == MANIFEST_SHA256
    assert load().digest == MANIFEST_SHA256
    assert not schema.FIXTURES.is_relative_to(ROOT)
    for path in Path("src/mcp_crypto").rglob("*.py"):
        assert "evaluation.tae" not in path.read_text(encoding="utf8")
    for node in ast.walk(ast.parse(Path(oracle.__file__).read_text(encoding="utf8"))):
        if isinstance(node, ast.ImportFrom):
            assert node.module in {"dataclasses", "datetime", "fractions", "typing"}
        assert not isinstance(node, ast.Import)

    def forbidden(*args: object) -> None:
        pytest.fail("production path used")

    monkeypatch.setattr(fixture, "load", forbidden)
    monkeypatch.setattr(Service, "execute", forbidden)
    monkeypatch.setattr(Journal, "prefix", forbidden)
    for case in cases():
        oracle.evaluate(case.dataset, case.task.model_dump())
        read(case, "overwrite")
        read(case, "event_time")


def test_positive_control_detects_unrelated_mutation(monkeypatch: pytest.MonkeyPatch) -> None:
    case = CASES["Q02"]
    monkeypatch.setattr(strategies, "quality", lambda *args: None)
    assert read(case, "overwrite").outcome.value == "100"
    assert read(case, "event_time").outcome.value == "100"
    assert oracle.evaluate(case.dataset, case.task.model_dump()).reason == "stale"


def test_hidden_source_data_stays_private(monkeypatch: pytest.MonkeyPatch) -> None:
    from evaluation.tae import schema

    def forbidden(*args: object) -> None:
        pytest.fail("oracle called during strategy execution")

    monkeypatch.setattr(oracle, "evaluate", forbidden)
    monkeypatch.setattr(schema, "expectations", forbidden)
    for case in cases():
        for mode in STRATEGIES:
            read(case, mode)
        assert case.prompt == case.task.question


def test_missing_clock_bound_is_never_a_price() -> None:
    case = CASES["Q01"]
    dataset = deepcopy(case.dataset)
    dataset["checkpoints"][0]["local_error_ms"] = None
    changed = replace(case, dataset=dataset, journal=journal_for(dataset))
    expected = oracle.evaluate(dataset, case.task.model_dump())
    assert expected.reason == "clock_unknown" and expected.value is None
    assert all(read(changed, mode).outcome == expected for mode in STRATEGIES)


def test_exposure_is_distinct_from_an_incorrect_value() -> None:
    # Selected future facts and causal suffixes are different from merely reading a long journal.
    for case in CASES.values():
        cp = case.journal.checkpoint()
        for mode in STRATEGIES:
            result = read(case, mode)
            after_frontier = any(offset > cp.frontier_offset for offset in result.dependencies)
            future_rows = []
            for offset in result.outcome.selected:
                row = case.journal.rows[int(offset) - 1]
                if isinstance(row, QuoteRow):
                    assert row.value.event_at is not None
                    if row.value.event_at > cp.event_horizon:
                        future_rows.append(offset)
                elif isinstance(row, CandleRow):
                    assert row.value.finalized
                    if row.value.open_at + timedelta(minutes=1) > cp.event_horizon:
                        future_rows.append(offset)
            if mode == "replay":
                assert not after_frontier and not future_rows
            elif mode == "event_time":
                assert not future_rows
            if case.task.task_id == "L04" and mode == "overwrite":
                assert result.outcome.value == "99" and not after_frontier and not future_rows
            if case.task.task_id == "F03" and mode == "event_time":
                assert result.outcome.reason == "stale" and after_frontier
            if case.task.task_id == "C04" and mode == "overwrite":
                assert future_rows == ["3"] and not after_frontier
