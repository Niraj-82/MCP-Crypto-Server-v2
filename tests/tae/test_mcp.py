import asyncio
import json
import socket
from pathlib import Path

import pytest
from jsonschema import validate  # type: ignore[import-untyped]
from mcp import Client, types

from evaluation.tae import deterministic, dispatch, schema
from evaluation.tae.dispatch import Session, discover, invoke
from evaluation.tae.schema import cases
from evaluation.tae.score import Trace
from evaluation.tae.strategies import Strategy
from mcp_crypto.application.ports import Grant
from mcp_crypto.interfaces import mcp

pytestmark = pytest.mark.asyncio
CASES = {c.task.task_id: c for c in cases()}


@pytest.mark.parametrize("mode", deterministic.MODES)
async def test_contract_and_budget(mode: Strategy, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("network or private expectation access")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(socket, "getaddrinfo", forbidden)
    monkeypatch.setattr(schema, "expectations", forbidden)
    before = asyncio.all_tasks()
    for key in ("R02", "Q03", "C05", "C01"):
        case = CASES[key]
        session = Session(case, mode)
        assert session.calls == session.reads == 0
        async with Client(session.server(), mode="auto", cache=None) as client:
            tools = (await client.list_tools()).tools
            assert tools == [t for t in mcp.tools() if t.name in dispatch.TOOLS]
            assert client.protocol_version == mcp.VERSION
            assert set(t.name for t in tools) == set(dispatch.TOOLS)
            result = await client.call_tool(case.task.tool, case.task.intent)
            assert isinstance(result.content[0], types.TextContent)
            assert json.loads(result.content[0].text) == result.structured_content
            tool = next(t for t in tools if t.name == case.task.tool)
            validate(result.structured_content, tool.output_schema)
            text = result.content[0].text
            assert not any(
                k in text
                for k in ("expected", "dependencies", "oracle", "strategy", "causal_offsets")
            )
            assert not result.is_error
            if key == "C05":
                assert result.structured_content["result"]["data"]["gaps"]
            if key == "Q03":
                assert result.structured_content["result"]["data"] is None
            assert session.reads == 1
            second = await invoke(client, case.task.tool, case.task.intent)
            assert second == result.structured_content
            denied = await invoke(client, case.task.tool, case.task.intent)
            assert denied["result"]["code"] == "budget_exhausted"
            assert session.reads == 2 and session.evidence is None
    assert asyncio.all_tasks() == before


@pytest.mark.parametrize("mode", deterministic.MODES)
async def test_decoys_before_read(mode: Strategy, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object) -> None:
        pytest.fail("rejected scope dispatched")

    monkeypatch.setattr(dispatch, "execute", forbidden)
    for case in CASES.values():
        if case.task.decoy_id:
            session = Session(case, mode)
            async with Client(session.server(), mode="auto") as client:
                await discover(client)
                args = {**CASES["F01"].task.intent, "checkpoint_id": case.task.decoy_id}
                result = await invoke(client, "compare_quotes", args)
                assert result["result"]["code"] == (
                    "wrong_tool" if case.task.task_id == "F05" else "wrong_checkpoint"
                )
                assert session.reads == 0 and session.evidence is None
                assert set(result["result"]) == {
                    "status",
                    "schema_version",
                    "code",
                    "mode",
                    "retryable",
                }


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"checkpoint_id": None}, "wrong_checkpoint"),
        ({"checkpoint_id": "unknown"}, "wrong_checkpoint"),
        ({"partial": True}, "wrong_arguments"),
        ({"max_age_ms": 1}, "wrong_arguments"),
        ({"venues": ["A", "A"]}, "wrong_arguments"),
        ({"metric": "ask"}, "wrong_arguments"),
        ({"max_age_ms": True}, "invalid_arguments"),
        ({"extra": "x"}, "invalid_arguments"),
        ({"extra": "x" * 65536}, "input_too_large"),
    ],
)
async def test_invalid_arguments(change: dict[str, object], error: str) -> None:
    case = CASES["F01"]
    session = Session(case, "replay")
    async with Client(session.server(), mode="auto") as client:
        result = await invoke(client, case.task.tool, {**case.task.intent, **change})
        assert result["result"]["code"] == error and session.reads == 0


async def test_denial_and_size(monkeypatch: pytest.MonkeyPatch) -> None:
    class Restricted:
        def current(self) -> Grant:
            return Grant("test", 1, frozenset({"A"}))

    case = CASES["F01"]
    for mode in deterministic.MODES:
        session = Session(case, mode, Restricted())
        async with Client(session.server(), mode="auto") as client:
            result = await invoke(client, case.task.tool, case.task.intent)
            assert result["result"]["code"] == "source_denied" and session.reads == 0
    session = Session(case, "replay")
    monkeypatch.setattr(dispatch, "MAX_OUTPUT", 100)
    async with Client(session.server(), mode="auto") as client:
        result = await invoke(client, case.task.tool, case.task.intent)
        assert result["result"]["code"] == "output_too_large" and session.evidence is None


async def test_timeout_and_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    async def stalled(*args: object) -> str:
        await asyncio.Event().wait()
        return ""

    monkeypatch.setattr(deterministic, "discover", stalled)
    monkeypatch.setattr(deterministic, "TIMEOUT", 0.1)
    case = CASES["L01"]
    expected = next(outcome for key, outcome, _ in schema.expectations() if key == "L01")
    before = asyncio.all_tasks()
    result = await deterministic.run_case(case, "replay", "test", expected)
    assert result.primary.error == "timeout" and not result.score.completed
    assert not result.score.correct_abstention and result.answer is None
    assert asyncio.all_tasks() == before


async def test_wire_text_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    async def malformed(*args: object) -> types.CallToolResult:
        return types.CallToolResult(
            content=[types.TextContent(text="{}")], structured_content={"result": {"status": "ok"}}
        )

    monkeypatch.setattr(Client, "call_tool", malformed)
    async with Client(Session(CASES["R02"], "replay").server(), mode="auto") as client:
        with pytest.raises(ValueError, match="invalid tool result"):
            await invoke(client, "compare_quotes", {})


async def test_matrix_round_trip(tmp_path: Path) -> None:
    traces = await deterministic.matrix("test")
    deterministic.verify(traces)
    assert len(traces) == 90 and sum(t.probe is not None for t in traces) == 15
    raw = tmp_path / "traces.jsonl"
    raw.write_text("".join(t.model_dump_json() + "\n" for t in traces), encoding="utf8")
    restored = [
        Trace.model_validate_json(line) for line in raw.read_text(encoding="utf8").splitlines()
    ]
    assert deterministic.report(restored) == deterministic.report(traces)
    for mode in deterministic.MODES:
        group = [t for t in traces if t.strategy == mode]
        assert len(group) == 30
        assert sum(t.probe is not None and t.probe.rejected for t in group) == 5
        assert all(t.primary.reads == 1 for t in group)
    with pytest.raises(ValueError, match="incomplete matrix"):
        deterministic.verify(traces[:-1])
