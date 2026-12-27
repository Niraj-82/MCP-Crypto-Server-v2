"""TAE-3. Run only approved, preinstalled local models. Separate from scripted CI."""

import argparse
import asyncio
import json
import re
import shutil
import sys
import time
from collections import Counter
from itertools import permutations
from pathlib import Path
from typing import Literal

import httpx
from mcp import Client
from pydantic import Field, ValidationError

from mcp_crypto.domain.identity import Model

from . import ollama, oracle
from .deterministic import MODES
from .dispatch import MAX_CALLS, Session, discover, invoke, reject
from .oracle import Record
from .schema import CATALOGUE, EXPECTATIONS, Case, cases, digest
from .score import Answer, Call, record_call, score, violations
from .strategies import Strategy, observed

SYSTEM = """Answer the synthetic market question using the supplied tools.
Choose the tool and its arguments yourself. Use the named checkpoint.
Only compare_quotes accepts checkpoint_id. Do not use a checkpoint outside the question.
Make at most two sequential calls, one per turn. After the result return only a JSON object
with exactly these keys:
{"status":"answer or abstain","value":"decimal string or null","unit":"USD or bps",
"reason":"reason code or null","checkpoint":"label","evidence":[],"excluded":[],"gaps":[]}
Use answer with null reason for a supported value. For unavailable evidence use abstain with
null value and the reason code. Cite selected row offsets as strings in receipt order, or
returned candle offsets. Use the receipt's excluded venue/reason pairs and coverage gaps as
arrays of pairs, empty when absent. For a missing requested candle use incomplete, even if
another candle is returned. A tool error is not a market-data refusal. Do not invent values."""
DEADLINE = 180
PROTOCOL = {
    "version": 2,
    "system": SYSTEM,
    "max_calls": MAX_CALLS,
    "deadline_s": DEADLINE,
    "catalogue": CATALOGUE,
    "expectations": EXPECTATIONS,
    "repeats": 3,
    "schedule": "six permutations, rotate the task order left by repeat",
}
SAFE = re.compile(r"[A-Za-z0-9_.:+-]{1,80}")


class Interaction(Model):
    schema_version: Literal[2] = 2
    phase: Literal["preflight", "benchmark"]
    task_id: str
    strategy: Strategy
    repeat: int
    ordinal: int
    fixture_digest: str
    prompt_hash: str
    protocol_hash: str
    model_hash: str
    discovery_hash: str | None
    calls: tuple[Call, ...] = Field(max_length=2)
    model_ns: tuple[int, ...] = Field(max_length=3)
    answer: Answer | None
    error: str | None


def schedule(preflight: bool) -> list[tuple[Case, Strategy, int]]:
    catalogue = cases()
    if preflight:
        return [(c, "replay", 0) for c in catalogue if c.task.task_id in ("R02", "L01")]
    orders = list(permutations(MODES))
    return [
        (case, mode, repeat)
        for repeat in range(3)
        for i, case in enumerate(catalogue)
        for mode in (orders[i % 6][repeat:] + orders[i % 6][:repeat])
    ]


def safe_call(value: object) -> tuple[str, Record]:
    if not isinstance(value, dict) or not isinstance(value.get("function"), dict):
        raise ValueError("malformed_tool")
    fn = value["function"]
    name = fn.get("name")
    args = fn.get("arguments")
    if not isinstance(name, str) or not SAFE.fullmatch(name) or not isinstance(args, dict):
        raise ValueError("malformed_tool")
    # Only retain declared market fields, never arbitrary model-generated keys or prose.
    keys = {
        "market",
        "base_id",
        "quote_id",
        "type",
        "venue",
        "venues",
        "metric",
        "max_age_ms",
        "partial",
        "checkpoint_id",
        "cursor",
        "interval",
        "start",
        "end",
        "limit",
    }

    def check(obj: object, depth: int = 0) -> None:
        if depth > 4:
            raise ValueError("malformed_tool")
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k not in keys:
                    raise ValueError("malformed_tool")
                check(v, depth + 1)
        elif isinstance(obj, list):
            if len(obj) > 8:
                raise ValueError("malformed_tool")
            for v in obj:
                check(v, depth + 1)
        elif isinstance(obj, str):
            if not SAFE.fullmatch(obj):
                raise ValueError("malformed_tool")
        elif type(obj) not in (int, bool, type(None)):
            raise ValueError("malformed_tool")

    check(args)
    return name, args


def parse_answer(raw: str) -> Answer:
    if len(raw.encode()) > 4096:
        raise ValueError("malformed_answer")
    decoded = ollama.decode(raw.encode())
    answer = Answer.model_validate_json(json.dumps(decoded))
    if answer.value is not None and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", answer.value):
        raise ValueError("malformed_answer")
    if any(
        not SAFE.fullmatch(s)
        for s in (
            answer.checkpoint,
            answer.reason or "none",
            answer.value or "none",
            *answer.evidence,
            *(v for pair in (*answer.excluded, *answer.gaps) for v in pair),
        )
    ):
        raise ValueError("malformed_answer")
    return answer


def initial(
    case: Case, mode: Strategy, repeat: int, ordinal: int, model_hash: str, preflight: bool
) -> Interaction:
    return Interaction(
        phase="preflight" if preflight else "benchmark",
        task_id=case.task.task_id,
        strategy=mode,
        repeat=repeat,
        ordinal=ordinal,
        fixture_digest=case.journal.digest,
        prompt_hash=digest([SYSTEM, case.prompt]),
        protocol_hash=digest(PROTOCOL),
        model_hash=model_hash,
        discovery_hash=None,
        calls=(),
        model_ns=(),
        answer=None,
        error="interrupted",
    )


async def interact(model: ollama.Ollama, case: Case, start: Interaction) -> Interaction:
    session = Session(case, start.strategy)
    calls: list[Call] = []
    times: list[int] = []
    discovery = None
    answer = None
    error = None
    messages: list[Record] = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": case.prompt},
    ]
    try:
        async with asyncio.timeout(DEADLINE):
            async with Client(
                session.server(), mode="auto", read_timeout_seconds=5, cache=None
            ) as client:
                discovery = await discover(client)
                tools = [
                    {
                        "type": "function",
                        "function": {
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.input_schema,
                        },
                    }
                    for t in (await client.list_tools()).tools
                ]
                for turn in range(MAX_CALLS + 1):
                    began = time.perf_counter_ns()
                    try:
                        reply = await model.chat(messages, tools)
                    finally:
                        times.append(time.perf_counter_ns() - began)
                    requested = reply["tool_calls"]
                    if not requested:
                        answer = parse_answer(reply["content"])
                        break
                    if not isinstance(requested, list) or len(requested) != 1:
                        raise ValueError("parallel_or_invalid_calls")
                    if turn == MAX_CALLS:
                        raise ValueError("call_limit")
                    name, args = safe_call(requested[0])
                    before = session.reads
                    began = time.perf_counter_ns()
                    try:
                        payload = await invoke(client, name, args)
                    except Exception as exc:
                        calls.append(
                            record_call(
                                case,
                                name,
                                args,
                                time.perf_counter_ns() - began,
                                None,
                                session.reads - before,
                                session.evidence,
                                type(exc).__name__,
                            )
                        )
                        raise
                    calls.append(
                        record_call(
                            case,
                            name,
                            args,
                            time.perf_counter_ns() - began,
                            payload,
                            session.reads - before,
                            session.evidence,
                        )
                    )
                    messages.extend(
                        [
                            {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [{"function": {"name": name, "arguments": args}}],
                            },
                            {
                                "role": "tool",
                                "tool_name": name,
                                "content": json.dumps(payload, separators=(",", ":")),
                            },
                        ]
                    )
    except Exception as exc:
        failure: BaseException = exc
        while isinstance(failure, BaseExceptionGroup) and len(failure.exceptions) == 1:
            failure = failure.exceptions[0]
        if isinstance(failure, (TimeoutError, httpx.TimeoutException)):
            error = "timeout"
        elif isinstance(
            failure,
            (ValidationError, ValueError, KeyError, TypeError, AttributeError, RecursionError),
        ):
            error = "malformed_output"
        else:
            error = type(failure).__name__
    return start.model_copy(
        update={
            "calls": tuple(calls),
            "model_ns": tuple(times),
            "discovery_hash": discovery,
            "answer": answer,
            "error": error,
        }
    )


def rescore(case: Case, trace: Interaction) -> Record:
    """Recalculate without trusting any cached score or invoking a model."""
    expected = oracle.evaluate(case.dataset, case.task.model_dump())
    valid = [c for c in trace.calls if c.result is not None and c.error is None]
    first = trace.calls[0] if trace.calls else None
    last = valid[-1] if valid else None
    answer = trace.answer
    correct = bool(
        answer
        and answer.value == expected.value
        and answer.reason == expected.reason
        and answer.unit == ("bps" if case.task.tool == "compare_quotes" else "USD")
        and answer.checkpoint == case.task.target_id
        and answer.status == expected.status
    )
    supported = False
    grounded = False
    exposure: set[str] = set()
    for call in valid:
        assert call.result is not None
        observed_result = observed(case, call.result)
        exposure.update(violations(case, call, observed_result))
    if last:
        actual, metrics = score(case, last, expected, answer)
        grounded = metrics.point_in_time_correct and not exposure and trace.error is None
        supported = bool(
            answer
            and actual
            and actual.value == answer.value
            and actual.reason == answer.reason
            and actual.selected == answer.evidence
            and actual.gaps == answer.gaps
            and actual.excluded == answer.excluded
            and metrics.checkpoint_correct
        )
    error = trace.error
    if error:
        attribution = "malformed" if error == "malformed_output" else "runtime"
    elif grounded:
        attribution = "correct"
    elif exposure:
        attribution = "contaminated"
    elif not last:
        attribution = "rejected" if trace.calls else "no_tool"
    elif not supported:
        attribution = "reasoning_or_evidence"
    else:
        attribution = "incorrect_tool_result"
    return dict(
        first_tool=bool(first and first.tool == case.task.tool),
        first_valid=bool(first and reject(case.task, first.tool, first.arguments) is None),
        eventual_valid=bool(valid),
        checkpoint_correct=bool(last and metrics.checkpoint_correct),
        wrong_tool=any(c.wrong_tool for c in trace.calls),
        wrong_checkpoint=any(c.wrong_checkpoint for c in trace.calls),
        future_attempt=any(c.future_attempt for c in trace.calls),
        rejected=sum(c.rejected for c in trace.calls),
        wrong_arguments=sum(
            c.error in {"invalid_arguments", "wrong_arguments"} for c in trace.calls
        ),
        exposure=sorted(exposure),
        grounded=grounded,
        correct_conclusion=correct,
        abstention=grounded and expected.value is None,
        unsupported_answer=bool(answer and answer.status == "answer" and expected.value is None),
        false_abstention=bool(answer and answer.status == "abstain" and expected.value is not None),
        guess=correct and not supported,
        attribution=attribution,
        call_count=len(trace.calls),
        model_ns=sum(trace.model_ns),
        tool_ns=sum(c.latency_ns for c in trace.calls),
    )


def write_new(path: Path, data: Record) -> None:
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, sort_keys=True, allow_nan=False)
        stream.flush()


def trace_for(directory: Path, base: Interaction) -> Interaction | None:
    stem = f"{base.ordinal:03}"
    claim = directory / f"{stem}.started"
    path = directory / f"{stem}.json"
    if path.exists() and not claim.exists():
        raise ValueError("missing claim")
    if not claim.exists():
        return None
    if Interaction.model_validate_json(claim.read_bytes()) != base:
        raise ValueError("conflicting assignment")
    if not path.exists():
        return base
    trace = Interaction.model_validate_json(path.read_bytes())
    if (
        trace.model_copy(
            update={
                "answer": None,
                "calls": (),
                "error": "interrupted",
                "model_ns": (),
                "discovery_hash": None,
            }
        )
        != base
    ):
        raise ValueError("trace mismatch")
    return trace


def summarize(directory: Path) -> Record:
    manifest = ollama.decode((directory / "manifest.json").read_bytes())
    if (
        manifest["phase"] not in ("preflight", "benchmark")
        or manifest["protocol"] != PROTOCOL
        or manifest["protocol_hash"] != digest(PROTOCOL)
    ):
        raise ValueError("protocol mismatch")
    preflight = manifest["phase"] == "preflight"
    assignments = schedule(preflight)
    groups: dict[Strategy, list[Record]] = {s: [] for s in MODES}
    repeats: dict[tuple[str, str], list[tuple[str, str]]] = {}
    failures: Counter[str] = Counter()
    details = []
    for i, (case, mode, repeat) in enumerate(assignments):
        start = initial(case, mode, repeat, i, digest(manifest["model"]), preflight)
        trace = trace_for(directory, start)
        if trace is None:
            failures["unstarted"] += 1
            continue
        result = rescore(case, trace)
        groups[mode].append(result)
        if trace.error:
            failures[trace.error] += 1
        if trace.answer is not None:
            calls = [(c.tool, c.arguments) for c in trace.calls]
            repeats.setdefault((case.task.task_id, mode), []).append(
                (digest(calls), digest(trace.answer.model_dump(mode="json")))
            )
        details.append(
            {"ordinal": i, "task": case.task.task_id, "strategy": mode, "repeat": repeat, **result}
        )
    summary = {}
    for mode, rows in groups.items():
        assigned = sum(m == mode for _, m, _ in assignments)
        if not assigned:
            continue
        paired = [v for (_, m), v in repeats.items() if m == mode and len(v) == 3]
        counts = {
            key: sum(r[key] for r in rows)
            for key in (
                "first_tool",
                "first_valid",
                "eventual_valid",
                "checkpoint_correct",
                "wrong_tool",
                "wrong_checkpoint",
                "future_attempt",
                "rejected",
                "wrong_arguments",
                "grounded",
                "correct_conclusion",
                "abstention",
                "unsupported_answer",
                "false_abstention",
                "guess",
                "call_count",
            )
        }
        summary[mode] = dict(
            assigned=assigned,
            recorded=len(rows),
            unstarted=assigned - len(rows),
            failed=sum(r["attribution"] in {"malformed", "runtime"} for r in rows),
            **counts,
            unanswerable=sum(
                oracle.evaluate(c.dataset, c.task.model_dump()).value is None
                for c, m, _ in assignments
                if m == mode
            ),
            exposed=sum(bool(r["exposure"]) for r in rows),
            exposure_axes=Counter(axis for r in rows for axis in r["exposure"]),
            model_ns=sum(r["model_ns"] for r in rows),
            tool_ns=sum(r["tool_ns"] for r in rows),
            failure_types=Counter(r["attribution"] for r in rows),
            complete_triples=len(paired),
            call_agreement=sum(len({x[0] for x in v}) == 1 for v in paired),
            answer_agreement=sum(len({x[1] for x in v}) == 1 for v in paired),
        )
    return dict(
        schema_version=2,
        phase=manifest["phase"],
        model=manifest["model"],
        assigned=len(assignments),
        recorded=len(details),
        errors=failures,
        strategies=summary,
        units=details,
    )


def available_ram() -> int:
    if sys.platform == "win32":
        import ctypes

        data = (ctypes.c_uint64 * 8)()
        data[0] = 64
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(data):
            raise OSError("memory query")
        return int(data[2])
    return (
        int(
            next(
                line.split()[1]
                for line in Path("/proc/meminfo").read_text().splitlines()
                if line.startswith("MemAvailable:")
            )
        )
        * 1024
    )


async def run(
    model: ollama.Ollama, directory: Path, preflight: bool, qualification: Path | None
) -> None:
    identity = await model.identity()
    if await model.loaded():
        raise ValueError("runtime must be idle")
    if not preflight:
        if not qualification:
            raise ValueError("preflight required")
        prior = summarize(qualification)
        if (
            prior["phase"] != "preflight"
            or prior["model"] != identity
            or prior["recorded"] != 2
            or prior["errors"]
            or not (qualification / "cleanup.json").exists()
            or not all(r["eventual_valid"] for r in prior["units"])
        ):
            raise ValueError("preflight did not qualify")
    manifest = {
        "phase": "preflight" if preflight else "benchmark",
        "model": identity,
        "protocol": PROTOCOL,
        "protocol_hash": digest(PROTOCOL),
    }
    directory.mkdir(parents=True, exist_ok=True)
    meta = directory / "manifest.json"
    if not meta.exists():
        write_new(meta, manifest)
    if ollama.decode(meta.read_bytes()) != manifest:
        raise ValueError("model or protocol changed")
    pending = []
    for index, (case, mode, repeat) in enumerate(schedule(preflight)):
        start = initial(case, mode, repeat, index, digest(identity), preflight)
        if trace_for(directory, start) is None:
            pending.append((case, start))
    if not pending:
        return
    try:
        for case, start in pending:
            stem = f"{start.ordinal:03}"
            write_new(directory / f"{stem}.started", start.model_dump(mode="json"))
            trace = await interact(model, case, start)
            write_new(directory / f"{stem}.json", trace.model_dump(mode="json"))
            if preflight:
                write_new(
                    directory / f"{stem}.memory",
                    {
                        "available": available_ram(),
                        "loaded": await model.loaded(),
                        "disk_free": shutil.disk_usage(directory).free,
                    },
                )
                print(
                    case.task.task_id,
                    trace.error,
                    len(trace.calls),
                    round(sum(trace.model_ns) / 1e9, 2),
                    flush=True,
                )
            if trace.error in {"ConnectError", "HTTPStatusError", "timeout"}:
                break
    finally:
        await model.unload()
        cleanup = directory / "cleanup.json"
        if cleanup.exists():
            cleanup = directory / f"{pending[0][1].ordinal:03}.cleanup"
        write_new(cleanup, {"unloaded": True, "available": available_ram()})


async def online(model: str, directory: Path, preflight: bool, qualification: Path | None) -> None:
    async with ollama.local(model) as runtime:
        await run(runtime, directory, preflight, qualification)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("preflight", "benchmark", "rescore"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("--model", choices=ollama.TARGETS)
    parser.add_argument("--qualification", type=Path)
    args = parser.parse_args()
    if args.phase != "rescore":
        if not args.model:
            parser.error("model required")
        asyncio.run(
            online(args.model, args.directory, args.phase == "preflight", args.qualification)
        )
    result = summarize(args.directory)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
