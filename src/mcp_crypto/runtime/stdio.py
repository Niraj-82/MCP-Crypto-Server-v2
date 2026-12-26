"""Newline-delimited MCP, with framing before SDK dispatch."""

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

from mcp import types

from mcp_crypto.adapters.fixture import load
from mcp_crypto.interfaces.mcp import error

from .config import LocalGrants
from .gateway import LIMIT, Gateway, decode, encode


async def frames(read: Callable[[int], Awaitable[bytes]]) -> AsyncIterator[bytes]:
    line = bytearray()
    deadline = None
    while True:
        async with asyncio.timeout_at(deadline):
            chunk = await read(min(4096, LIMIT + 1 - len(line)))
        if not chunk:
            if line:
                raise ValueError("unterminated_frame")
            return
        for byte in chunk:
            if byte == 10:
                yield bytes(line)
                line.clear()
                deadline = None
            else:
                if not line:
                    deadline = asyncio.get_running_loop().time() + 5
                line.append(byte)
                if len(line) > LIMIT:
                    raise ValueError("frame_limit")


async def serve(
    gate: Gateway,
    read: Callable[[int], Awaitable[bytes]],
    write: Callable[[bytes], Awaitable[None]],
) -> None:
    running: dict[int | str, asyncio.Task[None]] = {}
    lock = asyncio.Lock()

    owner = asyncio.current_task()
    assert owner is not None

    async def send(status: int, data: bytes) -> None:
        async with lock:
            if not gate.ready:
                return
            try:
                await write(data + b"\n")
            except BaseException:
                # A partial line makes the channel unusable. Stop before another writer.
                gate.ready = False
                owner.cancel()
                raise

    async def handle(body: dict[str, Any], key: int | str) -> None:
        try:
            await gate.respond(body, send)
        finally:
            running.pop(key, None)

    async with asyncio.TaskGroup() as group:
        try:
            async for raw in frames(read):
                try:
                    body = decode(raw)
                except (ValueError, RecursionError):
                    await send(400, encode(error(None, -32700, "parse_error")[1]))
                    continue
                key = body.get("id")
                if "id" not in body:
                    try:
                        notice = types.JSONRPCNotification.model_validate(body)
                        if set(body) - {"jsonrpc", "method", "params"} or not notice.method:
                            raise ValueError
                    except ValueError:
                        await send(400, encode(error(None, -32600, "invalid_request")[1]))
                        continue
                    if notice.method == "notifications/cancelled":
                        params = body.get("params")
                        target = params.get("requestId") if isinstance(params, dict) else None
                        if type(target) in (str, int) and target in running:
                            running[target].cancel()
                    continue
                if not isinstance(key, (str, int)) or isinstance(key, bool) or key in running:
                    await send(400, encode(error(None, -32600, "invalid_request")[1]))
                    continue
                if len(running) >= 64:
                    await send(503, encode(error(key, -32603, "busy")[1]))
                    continue
                running[key] = group.create_task(handle(body, key))
                await asyncio.sleep(0)
        except (ValueError, TimeoutError):
            for task in running.values():
                task.cancel()
        finally:
            if running:
                _, pending = await asyncio.wait(running.values(), timeout=5)
                for task in pending:
                    task.cancel()
            gate.ready = False


async def read_pipe(size: int) -> bytes:
    while True:
        try:
            return os.read(0, size)
        except BlockingIOError:
            await asyncio.sleep(0.005)


async def write_pipe(data: bytes) -> None:
    view = memoryview(data)
    while view:
        try:
            written = os.write(1, view)
        except BlockingIOError:
            await asyncio.sleep(0.005)
            continue
        if not written:
            raise BrokenPipeError
        view = view[written:]


async def main() -> None:
    if sys.platform == "win32":
        import msvcrt

        for fd in (0, 1):
            msvcrt.setmode(fd, os.O_BINARY)
    for fd in (0, 1):
        os.set_blocking(fd, False)
    await serve(Gateway(load(), LocalGrants()), read_pipe, write_pipe)


if __name__ == "__main__":
    asyncio.run(main())
