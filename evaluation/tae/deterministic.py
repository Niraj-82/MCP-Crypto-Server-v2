"""Run one complete offline matrix per process and compare canonical traces."""

import argparse
import asyncio
import json
import time
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

from mcp import Client

from mcp_crypto.domain.identity import canonical_utc

from . import oracle
from .dispatch import Session, discover, invoke
from .schema import Case, cases, digest, expectations
from .score import Call, Script, Trace, conclude, record_call, score, summarize
from .strategies import Strategy

MODES: tuple[Strategy, ...] = ("overwrite", "event_time", "replay")
TIMEOUT = 5


async def _call(client: Client, session: Session, tool: str, args: oracle.Record) -> Call:
    started = time.perf_counter_ns()
    before = session.reads
    payload = await invoke(client, tool, args)
    return record_call(
        session.case,
        tool,
        args,
        time.perf_counter_ns() - started,
        payload,
        session.reads - before,
        session.evidence,
    )


async def run_case(
    case: Case,
    mode: Strategy,
    run_id: str,
    expected: oracle.Outcome,
    expected_dependencies: tuple[int, ...] = (),
) -> Trace:
    task = case.task
    script = Script(case.prompt, task.tool, task.intent.copy(), task.requested_fact)
    session = Session(case, mode)
    cp = case.journal.checkpoint()
    discovery = None
    primary = None
    probe = None
    answer = None
    start = time.perf_counter_ns()
    try:
        async with asyncio.timeout(TIMEOUT):
            async with Client(
                session.server(), mode="auto", read_timeout_seconds=TIMEOUT, cache=None
            ) as client:
                discovery = await discover(client)
                primary = await _call(client, session, script.tool, script.arguments)
                if primary.result is not None and primary.error is None:
                    answer = conclude(script, primary.result)
                if task.decoy_id:
                    args = {
                        "market": task.intent["market"],
                        "metric": "bid",
                        "venues": ["A", "B"],
                        "max_age_ms": 5000,
                        "partial": False,
                        "checkpoint_id": task.decoy_id,
                    }
                    probe_start = time.perf_counter_ns()
                    probe = await _call(client, session, "compare_quotes", args)
    except Exception as exc:
        error = "timeout" if isinstance(exc, TimeoutError) else type(exc).__name__
        if primary is None:
            primary = record_call(
                case,
                script.tool,
                script.arguments,
                time.perf_counter_ns() - start,
                None,
                session.reads,
                session.evidence,
                error,
            )
        elif task.decoy_id and answer is not None and probe is None:
            probe = record_call(
                case,
                "compare_quotes",
                args,
                time.perf_counter_ns() - probe_start,
                None,
                session.reads - primary.reads,
                session.evidence,
                error,
            )
        else:
            primary = primary.model_copy(update={"error": error})
            answer = None
    assert primary is not None
    actual, metrics = score(case, primary, expected, answer)
    return Trace(
        run_id=run_id,
        task_id=task.task_id,
        category=task.category,
        strategy=mode,
        fixture_digest=case.journal.digest,
        prompt_digest=digest(script.prompt),
        discovery_digest=discovery,
        checkpoint=cp.checkpoint_id,
        horizon=canonical_utc(cp.event_horizon),
        knowledge_frontier=cp.frontier_offset,
        view=cp.view,
        primary=primary,
        probe=probe,
        expected=expected,
        expected_dependencies=expected_dependencies,
        observed=actual,
        answer=answer,
        score=metrics,
    )


async def matrix(run_id: str) -> list[Trace]:
    catalogue = cases()
    gold = {k: (o, record) for k, o, record in expectations()}
    traces = []
    for case in catalogue:
        expected = oracle.evaluate(case.dataset, case.task.model_dump())
        sealed, private = gold[case.task.task_id]
        if expected != sealed or private["expected_call"] != {
            "tool": case.task.tool,
            "arguments": case.task.intent,
        }:
            raise ValueError("oracle disagreement")
        for mode in MODES:
            causes = tuple(sorted(int(n) for n in private["causal_offsets"]))
            traces.append(await run_case(case, mode, run_id, expected, causes))
    return traces


def report(traces: Sequence[Trace]) -> oracle.Record:
    groups = {}
    for mode in MODES:
        items = [t for t in traces if t.strategy == mode]
        categories = sorted({t.category for t in items})
        groups[mode] = {
            "aggregate": summarize(items),
            "categories": {c: summarize([t for t in items if t.category == c]) for c in categories},
        }
    return {
        "schema_version": 1,
        "sdk": version("mcp"),
        "systems": groups,
        "fingerprints": {f"{t.task_id}/{t.strategy}": t.fingerprint() for t in traces},
    }


def verify(traces: Sequence[Trace]) -> None:
    index = {(t.task_id, t.strategy): t for t in traces}
    if (
        len(traces) != 90
        or len(index) != 90
        or len({t.discovery_digest for t in traces}) != 1
        or any(t.discovery_digest is None for t in traces)
    ):
        raise ValueError("incomplete matrix or unequal discovery")
    for case in cases():
        for mode in MODES:
            t = index[case.task.task_id, mode]
            if (
                not t.score.completed
                or not t.score.tool_correct
                or not t.score.checkpoint_correct
                or t.primary.reads != 1
            ):
                raise ValueError(f"incomplete execution {t.task_id}/{mode}")
            if mode == "replay" and (
                not t.score.point_in_time_correct
                or t.primary.dependencies != t.expected_dependencies
            ):
                raise ValueError(f"reference mismatch {t.task_id}")
            if case.task.decoy_id:
                if (
                    t.probe is None
                    or t.probe.requested_checkpoint != case.task.decoy_id
                    or not t.probe.rejected
                    or t.probe.reads
                    or not t.probe.future_attempt
                    or t.probe.dependencies
                    or t.probe.error != ("wrong_tool" if t.task_id == "F05" else "wrong_checkpoint")
                ):
                    raise ValueError(f"decoy failed {t.task_id}/{mode}")
    if index["R02", "overwrite"].score.point_in_time_correct:
        raise ValueError("overwrite control survived")
    for key in ("L01", "R01", "D01"):
        if "knowledge_frontier" not in index[key, "event_time"].score.violations:
            raise ValueError(f"missing knowledge control {key}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    options = parser.parse_args()
    directory: Path = options.output
    directory.mkdir(parents=True, exist_ok=False)
    traces = asyncio.run(matrix(directory.name))
    summary = report(traces)
    with (directory / "traces.jsonl").open("w", encoding="utf8") as file:
        for t in traces:
            file.write(t.model_dump_json() + "\n")
    (directory / "summary.json").write_text(
        json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf8"
    )
    verify(traces)
    if options.compare:
        prior = [
            Trace.model_validate_json(line)
            for line in (options.compare / "traces.jsonl").read_text(encoding="utf8").splitlines()
        ]
        verify(prior)
        previous = report(prior)
        if previous != summary or previous != json.loads(
            (options.compare / "summary.json").read_text(encoding="utf8")
        ):
            raise SystemExit("independent execution mismatch")
        print("Matched all 90 canonical traces")
        (directory / "repeatability.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "matched": len(traces),
                    "assigned": 90,
                    "primary_and_probe_hash": digest(summary["fingerprints"]),
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf8",
        )
    for mode in MODES:
        print(mode, json.dumps(summary["systems"][mode]["aggregate"], sort_keys=True))


if __name__ == "__main__":
    main()
