"""Single-loop owner for bounded JSON and response leases."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

from mcp_crypto.adapters.fixture import reject_constant, unique
from mcp_crypto.application.ports import Denied, Grant, Grants, Reader
from mcp_crypto.interfaces import mcp, rest

from .config import FIXTURE_VENUES

LIMIT = 65536
MAX_OUTPUT = 256 * 1024
Send = Callable[[int, bytes], Awaitable[None]]


def decode(raw: bytes) -> dict[str, Any]:
    if len(raw) > LIMIT:
        raise ValueError
    value = json.loads(
        raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant
    )
    if not isinstance(value, dict):
        raise ValueError
    stack = [(value, 1)]
    count = 0
    while stack:
        item, depth = stack.pop()
        count += 1
        if count > 2048 or depth > 16:
            raise ValueError
        if isinstance(item, dict):
            for key in item:
                key.encode("utf-8")
            stack.extend((child, depth + 1) for child in item.values())
        elif isinstance(item, list):
            stack.extend((child, depth + 1) for child in item)
        elif isinstance(item, str):
            item.encode("utf-8")
        elif isinstance(item, float):
            raise ValueError
    return value


def encode(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload, separators=(",", ":"), allow_nan=False).encode()


def valid_grant(grant: Grant, venues: frozenset[str]) -> bool:
    return (
        isinstance(grant, Grant)
        and isinstance(grant.partition, str)
        and bool(grant.partition)
        and type(grant.epoch) is int
        and grant.epoch >= 0
        and isinstance(grant.venues, frozenset)
        and bool(grant.venues)
        and grant.venues <= venues
    )


class Gateway:
    def __init__(self, reader: Reader, grants: Grants, *, venues: frozenset[str] = FIXTURE_VENUES):
        if not isinstance(venues, frozenset) or not venues or not venues <= FIXTURE_VENUES:
            raise ValueError("invalid_fixture_authority")
        self.venues = venues
        self.service = rest.Service(reader, grants)
        self.sdk = mcp.server(self.service)
        self.active = 0
        self.ready = True

    async def respond(
        self,
        body: dict[str, Any],
        send: Send,
        *,
        tool: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        request_id = body.get("id")
        if type(request_id) not in (str, int):
            request_id = None
        if not self.ready or self.active >= 64:
            await send(503, b'{"error":"busy"}')
            return
        self.active += 1
        try:
            params = body.get("params")
            history = tool == "get_ohlcv" or (
                isinstance(params, dict) and params.get("name") == "get_ohlcv"
            )
            deadline = asyncio.get_running_loop().time() + (12 if history else 5)
            try:
                async with asyncio.timeout_at(deadline):
                    grant = self.service.grants.current()
                    if not valid_grant(grant, self.venues):
                        raise Denied()
                    if tool is None:
                        status, payload = await mcp.dispatch(self.sdk, grant, body, headers)
                    else:
                        status, payload = 200, self.service.execute(tool, body, grant)
                    encoded = encode(payload)
                    if len(encoded) > MAX_OUTPUT:
                        status, encoded = 413, encode(rest.failure("output_too_large"))
                        if tool is None:
                            status, encoded = (
                                400,
                                encode(mcp.error(request_id, -32602, "output_too_large")[1]),
                            )
                    await asyncio.sleep(0)
                    if self.service.grants.current() != grant or not self.ready:
                        raise Denied()
            except Denied:
                status, encoded = 403, encode(rest.failure("source_denied"))
                if tool is None:
                    status, encoded = 200, encode(mcp.error(request_id, -32603, "source_denied")[1])
            except rest.Invalid as exc:
                status, encoded = 422, encode(rest.failure(str(exc)))
            except TimeoutError:
                status, encoded = 504, encode(rest.failure("deadline", True))
            except Exception:
                status, encoded = 500, encode(rest.failure("internal_error"))
            if tool is None and status in (500, 504):
                encoded = encode(mcp.error(request_id, -32603, "request_failed")[1])
            if status == 504:
                deadline = asyncio.get_running_loop().time() + 1
            async with asyncio.timeout_at(min(deadline, asyncio.get_running_loop().time() + 5)):
                await send(status, encoded)
        finally:
            self.active -= 1
