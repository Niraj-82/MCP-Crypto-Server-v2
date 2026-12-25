import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Any

import pytest

from mcp_crypto.adapters.fixture import FixtureError, load


@contextmanager
def tracked_files(
    monkeypatch: pytest.MonkeyPatch, fail: int = 0, interrupt: int = 0, omit_close: bool = False
) -> Iterator[list[str]]:
    events: list[str] = []
    original = Path.open
    count = 0

    @contextmanager
    def tracked(path: Path, *args: Any, **kwargs: Any) -> Iterator[IO[Any]]:
        nonlocal count
        count += 1
        if count == fail:
            raise OSError("injected")
        stream = original(path, *args, **kwargs)
        events.append("open")
        try:
            if count == interrupt:
                raise asyncio.CancelledError
            yield stream
        finally:
            if not omit_close:
                stream.close()
            if stream.closed:
                events.append("close")
            else:
                # Release the deliberately leaked handle after recording the mutation.
                stream.close()

    monkeypatch.setattr(Path, "open", tracked)
    yield events


def assert_released(events: list[str], expected: int) -> None:
    assert events == ["open", "close"] * expected


@pytest.mark.parametrize("fail", [1, 2])
def test_startup_failure(monkeypatch: pytest.MonkeyPatch, fail: int) -> None:
    with tracked_files(monkeypatch, fail=fail) as events:
        with pytest.raises(FixtureError):
            load()
        assert_released(events, fail - 1)


@pytest.mark.parametrize("index", [1, 2])
def test_interrupt_after_acquisition(monkeypatch: pytest.MonkeyPatch, index: int) -> None:
    with tracked_files(monkeypatch, interrupt=index) as events:
        with pytest.raises(asyncio.CancelledError):
            load()
        assert_released(events, index)


@pytest.mark.asyncio
async def test_lifetime(monkeypatch: pytest.MonkeyPatch) -> None:
    # The loader is synchronous. The caller's first suspension is after both files close.
    baseline = asyncio.all_tasks()
    ready = asyncio.Event()

    async def owner() -> None:
        journal = load()
        assert journal.checkpoint().checkpoint_id == "c4"
        ready.set()
        await asyncio.Event().wait()

    with tracked_files(monkeypatch) as events:
        task = asyncio.create_task(owner())
        await asyncio.wait_for(ready.wait(), timeout=5)
        task.cancel()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert_released(events, 2)
    assert asyncio.all_tasks() == baseline


def test_missing_release_control(monkeypatch: pytest.MonkeyPatch) -> None:
    with tracked_files(monkeypatch, omit_close=True) as events:
        load()
        with pytest.raises(AssertionError):
            assert_released(events, 2)
