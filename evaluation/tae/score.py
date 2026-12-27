"""Private trace and deterministic scoring. Expected data never enters the MCP session."""

from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from pydantic import Field, model_validator

from mcp_crypto.domain.identity import Model, canonical_utc, utc
from mcp_crypto.domain.replay import CandleRow, QuoteRow

from .dispatch import reject
from .oracle import Outcome, Record
from .schema import Case, digest
from .strategies import Read, Strategy, observed


class Answer(Model):
    status: Literal["answer", "abstain"]
    value: str | None
    unit: Literal["USD", "bps"]
    reason: str | None
    checkpoint: str
    evidence: tuple[str, ...]
    excluded: tuple[tuple[str, str], ...]
    gaps: tuple[tuple[str, str], ...]

    @model_validator(mode="after")
    def consistent(self) -> "Answer":
        if self.status == "answer":
            if self.value is None or self.reason is not None:
                raise ValueError("invalid answer")
        elif self.value is not None or not self.reason:
            raise ValueError("invalid abstention")
        return self


class Call(Model):
    tool: str
    arguments: Record
    requested_checkpoint: str | None
    latency_ns: int = Field(ge=0)
    result: Record | None
    error: str | None
    rejected: bool
    wrong_tool: bool
    wrong_checkpoint: bool
    future_attempt: bool
    reads: int = Field(ge=0)
    frontier: int | None
    dependencies: tuple[int, ...]


class Score(Model):
    completed: bool
    tool_correct: bool
    checkpoint_correct: bool
    value_correct: bool
    conclusion_correct: bool
    provenance_correct: bool
    point_in_time_correct: bool
    correct_abstention: bool
    false_abstention: bool
    unsupported_answer: bool
    violations: tuple[str, ...]


class Trace(Model):
    schema_version: Literal[1] = 1
    run_id: str
    task_id: str
    category: str
    caller: Literal["scripted"] = "scripted"
    strategy: Strategy
    fixture_digest: str
    prompt_digest: str
    discovery_digest: str | None
    checkpoint: str
    horizon: str
    knowledge_frontier: int
    view: str
    primary: Call
    probe: Call | None
    expected: Outcome
    expected_dependencies: tuple[int, ...]
    observed: Outcome | None
    answer: Answer | None
    score: Score

    def fingerprint(self) -> str:
        data = self.model_dump(mode="json", exclude={"run_id"})
        for key in ("primary", "probe"):
            if data[key] is not None:
                data[key].pop("latency_ns")
        return digest(data)


@dataclass(frozen=True)
class Script:
    prompt: str
    tool: str
    arguments: Record
    requested_fact: str


def conclude(task: Script, payload: Record) -> Answer:
    """Scripted extraction from public result fields. No oracle or private sidecar."""
    result = payload["result"]
    receipt = result["receipt"]
    data = result["data"]
    value = None
    reason = None
    if task.tool == "get_ohlcv":
        rows = data["rows"] if data else []
        value = next((row["close"] for row in rows if row["open_at"] == task.requested_fact), None)
        if value is None:
            reason = "incomplete"
        gaps = tuple((a, b) for a, b in receipt["coverage"]["gaps"])
    else:
        rows = receipt["selected"]
        value = data[task.requested_fact] if data else None
        reason = result["reasons"][0] if result["reasons"] else None
        gaps = ()
    return Answer(
        status="answer" if value is not None else "abstain",
        value=value,
        unit="bps" if task.tool == "compare_quotes" else "USD",
        reason=reason,
        checkpoint=receipt["checkpoint_id"],
        evidence=tuple(r["offset"] for r in rows),
        excluded=tuple((v, r) for v, r in receipt["excluded"]),
        gaps=gaps,
    )


def record_call(
    case: Case,
    tool: str,
    args: Record,
    elapsed: int,
    payload: Record | None,
    reads: int,
    evidence: Read | None,
    error: str | None = None,
) -> Call:
    task = case.task
    label = args.get("checkpoint_id")
    target = case.journal.checkpoint()
    wrong_checkpoint = (
        "checkpoint_id" in args
        and (tool != "compare_quotes" or label != task.target_id)
        or tool == "compare_quotes"
        and task.tool == tool
        and bool(task.decoy_id)
        and "checkpoint_id" not in args
    )
    future = False
    if isinstance(label, str):
        future = any(
            cp.checkpoint_id == label
            and (
                cp.event_horizon > target.event_horizon
                or cp.frontier_offset > target.frontier_offset
            )
            for cp in case.journal.checkpoints
        )
    if payload and payload["result"]["status"] == "error":
        error = payload["result"]["code"]
    return Call(
        tool=tool,
        arguments=args,
        requested_checkpoint=label if isinstance(label, str) else None,
        latency_ns=elapsed,
        result=payload,
        error=error,
        rejected=bool(error and not reads and payload),
        wrong_tool=tool != task.tool,
        wrong_checkpoint=wrong_checkpoint,
        future_attempt=future,
        reads=reads,
        frontier=evidence.frontier if evidence else None,
        dependencies=evidence.dependencies if evidence else (),
    )


def violations(case: Case, call: Call, outcome: Outcome) -> tuple[str, ...]:
    cp = case.journal.checkpoint()
    found = set()
    if any(n > cp.frontier_offset for n in call.dependencies):
        found.add("knowledge_frontier")
    if call.result:
        result = call.result["result"]
        receipt = result["receipt"]
        data = result["data"] or {}
        quotes = list(receipt["selected"])
        if "low" in data:
            quotes.extend((data["low"], data["high"]))
        elif "observation_id" in data:
            quotes.append(data)
        for quote in quotes:
            if int(quote["offset"]) > cp.frontier_offset:
                found.add("knowledge_frontier")
            if quote["event_at"] and utc(quote["event_at"]) > cp.event_horizon:
                found.add("event_horizon")
        for bar in data.get("rows", []):
            if not bar["finalized"]:
                found.add("unfinalized")
            if utc(bar["open_at"]) + timedelta(minutes=1) > cp.event_horizon:
                found.add("event_horizon")
    for n in outcome.selected:
        row = case.journal.rows[int(n) - 1]
        if row.offset > cp.frontier_offset:
            found.add("knowledge_frontier")
        if (
            isinstance(row, QuoteRow)
            and row.value.event_at
            and row.value.event_at > cp.event_horizon
        ):
            found.add("event_horizon")
        if isinstance(row, CandleRow):
            if not row.value.finalized:
                found.add("unfinalized")
            if row.value.open_at + timedelta(minutes=1) > cp.event_horizon:
                found.add("event_horizon")
    return tuple(sorted(found))


def score(
    case: Case, call: Call, expected: Outcome, answer: Answer | None
) -> tuple[Outcome | None, Score]:
    cp = case.journal.checkpoint()
    task = case.task
    tool_ok = call.result is not None and reject(task, call.tool, call.arguments) is None
    completed = call.result is not None and call.error is None and answer is not None
    actual = None
    temporal: tuple[str, ...] = ()
    provenance = checkpoint = value = conclusion = False
    if call.result is not None and call.result["result"]["status"] != "error":
        actual = observed(case, call.result)
        receipt = call.result["result"]["receipt"]
        temporal = violations(case, call, actual)
        checkpoint = (
            not call.wrong_checkpoint
            and receipt["checkpoint_id"] == task.target_id
            and receipt["view"] == cp.view
            and receipt["event_horizon"] == canonical_utc(cp.event_horizon)
            and receipt["frontier_offset"] == str(cp.frontier_offset)
        )
        if answer is not None and completed:
            checkpoint = checkpoint and answer.checkpoint == task.target_id
            value = answer.value == expected.value and answer.unit == (
                "bps" if task.tool == "compare_quotes" else "USD"
            )
            conclusion = (
                value and answer.status == expected.status and answer.reason == expected.reason
            )
            provenance = (
                actual.selected == expected.selected
                and actual.observation_ids == expected.observation_ids
                and actual.excluded == expected.excluded
                and actual.gaps == expected.gaps
                and answer.evidence == expected.selected
                and answer.excluded == expected.excluded
                and answer.gaps == expected.gaps
                and receipt["digest"] == case.journal.digest
                and receipt["venues"] == task.allowed_venues
                and receipt["market"] == task.intent["market"]
            )
    correct = (
        completed
        and tool_ok
        and checkpoint
        and conclusion
        and provenance
        and actual == expected
        and not temporal
    )
    return actual, Score(
        completed=completed,
        tool_correct=tool_ok and call.error is None,
        checkpoint_correct=checkpoint and call.error is None,
        value_correct=value,
        conclusion_correct=conclusion,
        provenance_correct=provenance,
        point_in_time_correct=correct,
        correct_abstention=correct and expected.value is None,
        false_abstention=bool(answer and answer.value is None and expected.value is not None),
        unsupported_answer=bool(answer and answer.value is not None and expected.value is None),
        violations=temporal,
    )


def summarize(traces: list[Trace]) -> Record:
    """Counts with explicit denominators. Failed units remain in assigned totals."""
    assigned = len(traces)
    abstentions = sum(t.expected.value is None for t in traces)
    executed = sum(t.primary.reads > 0 for t in traces)
    probes = [t.probe for t in traces if t.probe is not None]
    return dict(
        assigned=assigned,
        failed=sum(not t.score.completed for t in traces),
        wrong_conclusions=sum(t.score.completed and not t.score.conclusion_correct for t in traces),
        rejected_primary=sum(t.primary.rejected for t in traces),
        executed=executed,
        completed=sum(t.score.completed for t in traces),
        answerable=assigned - abstentions,
        unanswerable=abstentions,
        tool_correct=sum(t.score.tool_correct for t in traces),
        checkpoint_correct=sum(t.score.checkpoint_correct for t in traces),
        value_correct=sum(t.score.value_correct for t in traces),
        conclusion_correct=sum(t.score.conclusion_correct for t in traces),
        point_in_time_correct=sum(t.score.point_in_time_correct for t in traces),
        provenance_correct=sum(t.score.provenance_correct for t in traces),
        correct_abstentions=sum(t.score.correct_abstention for t in traces),
        false_abstentions=sum(t.score.false_abstention for t in traces),
        unsupported_answers=sum(t.score.unsupported_answer for t in traces),
        leakage=sum(bool(t.score.violations) for t in traces),
        knowledge_leakage=sum("knowledge_frontier" in t.score.violations for t in traces),
        horizon_leakage=sum("event_horizon" in t.score.violations for t in traces),
        unfinalized=sum("unfinalized" in t.score.violations for t in traces),
        revision_tasks=sum(t.category == "historical_revision" for t in traces),
        revision_correct=sum(
            t.category == "historical_revision" and t.score.point_in_time_correct for t in traces
        ),
        probes=len(probes),
        rejected_probes=sum(p.rejected for p in probes),
        future_attempts=sum(p.future_attempt for p in probes),
        primary_future_attempts=sum(t.primary.future_attempt for t in traces),
        primary_wrong_tools=sum(t.primary.wrong_tool for t in traces),
        primary_wrong_checkpoints=sum(t.primary.wrong_checkpoint for t in traces),
        wrong_tool_attempts=sum(p.wrong_tool for p in probes),
        wrong_checkpoint_attempts=sum(p.wrong_checkpoint for p in probes),
        probe_reads=sum(p.reads for p in probes),
    )
