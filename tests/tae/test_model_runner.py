"""Offline model-runner checks. No model, network or daemon required."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from evaluation.tae import model_runner as runner
from evaluation.tae import ollama
from evaluation.tae.deterministic import MODES
from evaluation.tae.oracle import Record
from evaluation.tae.schema import cases, digest

CASES = {c.task.task_id: c for c in cases()}


def test_schedule() -> None:
    rows = runner.schedule(False)
    assert len(rows) == len({(c.task.task_id, m, r) for c, m, r in rows}) == 270
    for c in cases():
        groups = [
            [m for case, m, rep in rows if case.task.task_id == c.task.task_id and rep == r]
            for r in range(3)
        ]
        assert all(set(group) == set(MODES) for group in groups)
        assert all({group[i] for group in groups} == set(MODES) for i in range(3))


def reply(name: str, args: Record) -> Record:
    return {"tool_calls": [{"function": {"name": name, "arguments": args}}], "content": ""}


def final() -> Record:
    return {
        "tool_calls": [],
        "content": json.dumps(
            {
                "status": "answer",
                "value": "99.50",
                "unit": "bps",
                "reason": None,
                "checkpoint": "R02",
                "evidence": ["3", "6"],
                "excluded": [],
                "gaps": [],
            }
        ),
    }


class Fake(ollama.Ollama):
    def __init__(self, answers: list[Record]):
        self.answers = answers
        self.messages: list[list[Record]] = []
        self.unloaded = False

    async def chat(self, messages: list[Record], tools: list[Record]) -> Record:
        assert len(tools) == 3
        self.messages.append(messages.copy())
        return self.answers.pop(0)

    async def identity(self) -> Record:
        return {"model": "test-double", "digest": "0" * 64}

    async def unload(self) -> None:
        self.unloaded = True

    async def loaded(self) -> list[Record]:
        return []


@pytest.mark.asyncio
async def test_two_calls_and_no_hints() -> None:
    case = CASES["R02"]
    model = Fake([reply("get_ticker", {}), reply(case.task.tool, case.task.intent), final()])
    start = runner.initial(case, "replay", 0, 0, "test", False)
    trace = await runner.interact(model, case, start)
    assert len(trace.calls) == 2 and trace.calls[0].rejected and trace.calls[0].reads == 0
    assert trace.calls[1].reads == 1 and trace.error is None
    assert len(model.messages[0]) == 2 and model.messages[0][1]["content"] == case.prompt
    assert not any(
        label in str(model.messages) for label in ("causal_offsets", "oracle", "strategy")
    )
    assert model.messages[1][-1]["role"] == "tool"
    score = runner.rescore(case, trace)
    assert not score["first_tool"] and score["eventual_valid"] and score["grounded"]
    assert score["wrong_tool"] and not score["guess"]
    assert score["call_count"] == 2 and score["model_ns"] > 0 and score["tool_ns"] > 0
    assert runner.Interaction.model_validate_json(trace.model_dump_json()) == trace


@pytest.mark.asyncio
async def test_guess_and_rejected_checkpoint() -> None:
    case = CASES["F02"]
    model = Fake([reply("compare_quotes", {**case.task.intent, "checkpoint_id": "c6r"}), final()])
    trace = await runner.interact(model, case, runner.initial(case, "replay", 0, 0, "test", False))
    assert trace.calls[0].future_attempt and trace.calls[0].wrong_checkpoint
    assert not trace.calls[0].reads
    score = runner.rescore(case, trace)
    assert not score["grounded"] and not score["exposure"]
    case = CASES["R02"]
    trace = await runner.interact(
        Fake([final()]), case, runner.initial(case, "replay", 0, 0, "test", False)
    )
    assert runner.rescore(case, trace)["guess"]


@pytest.mark.asyncio
async def test_limits_and_malformed() -> None:
    case = CASES["R02"]
    start = runner.initial(case, "replay", 0, 0, "test", False)
    call = reply(case.task.tool, case.task.intent)
    trace = await runner.interact(Fake([call, call, call]), case, start)
    assert len(trace.calls) == 2 and trace.error == "malformed_output"
    for bad in (
        {"content": final()["content"].replace("99.50", "unknown"), "tool_calls": []},
        {"tool_calls": [{}, {}], "content": ""},
        {"content": "not json", "tool_calls": []},
        reply("get_ticker", {"secret": "hidden"}),
    ):
        trace = await runner.interact(Fake([bad]), case, start)
        assert trace.error == "malformed_output" and trace.answer is None
        assert "hidden" not in trace.model_dump_json()


@pytest.mark.asyncio
async def test_interruption_and_rescore(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    case = CASES["L01"]
    model = Fake([])
    start = runner.initial(case, "replay", 0, 0, digest(await model.identity()), True)
    runner.write_new(tmp_path / "000.started", start.model_dump(mode="json"))
    monkeypatch.setattr(runner, "available_ram", lambda: 4096)
    await runner.run(model, tmp_path, True, None)
    assert model.unloaded and len(model.messages) == 1
    assert not (tmp_path / "000.json").exists()
    assert runner.summarize(tmp_path)["errors"] == {"interrupted": 1, "IndexError": 1}
    result = runner.summarize(tmp_path)
    await runner.run(model, tmp_path, True, None)
    assert result == runner.summarize(tmp_path) and len(model.messages) == 1
    with pytest.raises(FileExistsError):
        runner.write_new(tmp_path / "000.started", {})


@pytest.mark.asyncio
async def test_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    async def stall(*args: Any) -> Record:
        await asyncio.Event().wait()
        return {}

    monkeypatch.setattr(Fake, "chat", stall)
    monkeypatch.setattr(runner, "DEADLINE", 0.1)
    case = CASES["Q02"]
    before = asyncio.all_tasks()
    trace = await runner.interact(
        Fake([]), case, runner.initial(case, "replay", 0, 0, "test", False)
    )
    assert trace.error == "timeout" and not runner.rescore(case, trace)["abstention"]
    assert asyncio.all_tasks() == before


@pytest.mark.asyncio
async def test_http_contract() -> None:
    def handle(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "127.0.0.1" and "authorization" not in req.headers
        body = json.loads(req.content)
        assert body["model"] == "qwen3:4b" and body["think"] is False
        assert body["stream"] is False and body["options"]["temperature"] == 0
        return httpx.Response(
            200, json={"done": True, "message": {"thinking": "private", "content": "{}"}}
        )

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(handle)
    ) as client:
        model = ollama.Ollama(client, "qwen3:4b")
        assert await model.chat([], []) == {"content": "{}", "tool_calls": []}
        with pytest.raises(ValueError):
            ollama.Ollama(client, "unapproved")


@pytest.mark.asyncio
async def test_contamination_remains_visible_across_two_calls() -> None:
    case = CASES["L01"]
    request = reply(case.task.tool, case.task.intent)
    trace = await runner.interact(
        Fake([request, request, final()]),
        case,
        runner.initial(case, "overwrite", 0, 0, "test", False),
    )
    result = runner.rescore(case, trace)
    assert result["eventual_valid"] and not result["grounded"]
    assert result["exposure"] == ["knowledge_frontier"]
    assert result["attribution"] == "contaminated"


@pytest.mark.asyncio
async def test_qualification_and_manifest_integrity(tmp_path: Path) -> None:
    model = Fake([final(), final()])
    preflight = tmp_path / "preflight"
    await runner.run(model, preflight, True, None)
    with pytest.raises(ValueError, match="did not qualify"):
        await runner.run(model, tmp_path / "benchmark", False, preflight)
    assert not (tmp_path / "benchmark").exists()
    manifest = preflight / "manifest.json"
    meta = json.loads(manifest.read_bytes())
    meta["protocol"]["repeats"] = 1
    manifest.write_text(json.dumps(meta), encoding="utf8")
    with pytest.raises(ValueError, match="protocol mismatch"):
        runner.summarize(preflight)


@pytest.mark.asyncio
async def test_grouped_rescore_and_resume(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    case = CASES["R02"]
    plan = [(case, mode, repeat) for repeat in range(3) for mode in MODES]
    monkeypatch.setattr(runner, "schedule", lambda preflight: plan[:2] if preflight else plan)
    monkeypatch.setattr(runner, "available_ram", lambda: 4096)
    request = reply(case.task.tool, case.task.intent)
    preflight = tmp_path / "preflight"
    benchmark = tmp_path / "benchmark"
    model = Fake([request, final()] * 2)
    await runner.run(model, preflight, True, None)
    model.answers = [request, final()] * len(plan)
    await runner.run(model, benchmark, False, preflight)
    result = runner.summarize(benchmark)
    assert result["assigned"] == result["recorded"] == 9
    assert result["errors"] == {}
    for mode, row in result["strategies"].items():
        assert row["assigned"] == row["recorded"] == row["eventual_valid"] == 3
        assert row["grounded"] == (0 if mode == "overwrite" else 3)
        assert row["complete_triples"] == row["call_agreement"] == row["answer_agreement"] == 1
    await runner.run(model, benchmark, False, preflight)
    assert result == runner.summarize(benchmark)
    assert len(model.messages) == 22
