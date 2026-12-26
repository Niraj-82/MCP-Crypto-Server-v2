"""Explicit loopback-only ASGI entry. No proxy, session or legacy fallback."""

import asyncio
import hmac
import re
import secrets
from typing import Any

import uvicorn
from starlette.types import Receive, Scope, Send

from mcp_crypto.adapters.fixture import load
from mcp_crypto.interfaces import mcp, rest

from .config import LocalGrants
from .gateway import LIMIT, Gateway, decode, encode
from .metrics import Metrics


class Reject(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code


def check(scope: Scope, host: str, secret: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    size = 0
    for key, value in scope["headers"]:
        size += len(key) + len(value)
        if size > 16384 or len(headers) >= 64:
            raise Reject(431, "headers")
        name = key.decode("latin1").lower()
        if name in headers:
            raise Reject(421 if name == "host" else 400, "duplicate_header")
        headers[name] = value.decode("latin1")
    if headers.get("host") != host:
        raise Reject(421, "host")
    if "origin" in headers and headers["origin"] != "http://" + host:
        raise Reject(403, "origin")
    if scope.get("query_string") or not hmac.compare_digest(
        headers.get("authorization", "").encode("latin1"), b"Bearer " + secret.encode("ascii")
    ):
        raise Reject(401, "unauthorized")
    if scope.get("raw_path", scope["path"].encode()) != scope["path"].encode():
        raise Reject(400, "path")
    return headers


async def receive_body(receive: Receive, headers: dict[str, str]) -> dict[str, Any]:
    if (
        headers.get("content-type", "").lower().split(";")[0].strip() != "application/json"
        or "content-encoding" in headers
    ):
        raise Reject(415, "content_type")
    length = headers.get("content-length")
    if length is not None:
        if not re.fullmatch("[0-9]{1,10}", length) or "transfer-encoding" in headers:
            raise Reject(400, "framing")
        if int(length) > LIMIT:
            raise Reject(413, "too_large")
    if headers.get("transfer-encoding", "chunked").lower() != "chunked":
        raise Reject(400, "framing")
    raw = bytearray()
    async with asyncio.timeout(5):
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                raise asyncio.CancelledError
            if event["type"] != "http.request":
                raise Reject(400, "framing")
            chunk = event.get("body", b"")
            if len(raw) + len(chunk) > LIMIT:
                raise Reject(413, "too_large")
            raw.extend(chunk)
            if not event.get("more_body"):
                break
    if length is not None and len(raw) != int(length):
        raise Reject(400, "framing")
    try:
        return decode(bytes(raw))
    except (ValueError, RecursionError):
        raise Reject(400, "invalid_json") from None


class App:
    def __init__(self, port: int, secret: str, gate: Gateway):
        if not 1 <= port <= 65535 or not re.fullmatch("[A-Za-z0-9_-]{43,128}", secret):
            raise ValueError("unsafe_settings")
        self.host = f"127.0.0.1:{port}"
        self.secret = secret
        self.gate = gate
        self.metrics = Metrics()
        self.requests: set[asyncio.Task[Any]] = set()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] == "lifespan":
            await self.lifespan(receive, send)
            return
        path = scope["path"]
        method = scope["method"]
        started = False

        async def deliver(status: int, data: bytes) -> None:
            nonlocal started
            started = True
            self.metrics.observe(method, path, status)
            headers = [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]
            if status == 401:
                headers.append((b"www-authenticate", b"Bearer"))
            if status == 405:
                headers.append((b"allow", b"POST"))
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": data})

        task = asyncio.current_task()
        assert task is not None
        if len(self.requests) >= 64 or not self.gate.ready:
            await deliver(503, b'{"error":"busy"}')
            return
        self.requests.add(task)
        try:
            headers = check(scope, self.host, self.secret)
            if path.startswith("/api/v1/") or path in {
                "/metrics",
                "/docs",
                "/redoc",
                "/openapi.json",
            }:
                raise Reject(410, "retired")
            name = path[8:] if path.startswith("/api/v2/") else ""
            if path != "/mcp" and name not in rest.INPUTS:
                raise Reject(404, "unknown")
            if method != "POST":
                raise Reject(405, "method")
            if path == "/mcp":
                accept = {item.strip().lower() for item in headers.get("accept", "").split(",")}
                if not {"application/json", "text/event-stream"} <= accept:
                    raise Reject(406, "accept")
            if path == "/mcp" and not headers.get("mcp-protocol-version"):
                await deliver(400, encode(mcp.error(None, -32020, "missing_version")[1]))
                return
            body = await receive_body(receive, headers)
            if (
                path == "/mcp"
                and "id" not in body
                and body.get("jsonrpc") == "2.0"
                and body.get("method") in {"notifications/cancelled", "notifications/initialized"}
            ):
                await deliver(202, b"")
                return

            async def disconnect() -> None:
                while (await receive())["type"] != "http.disconnect":
                    await asyncio.sleep(0)

            work = asyncio.create_task(
                self.gate.respond(body, deliver, tool=name or None, headers=headers)
            )
            watcher = asyncio.create_task(disconnect())
            try:
                done, _ = await asyncio.wait({work, watcher}, return_when=asyncio.FIRST_COMPLETED)
                if work in done:
                    await work
            finally:
                for pending in (work, watcher):
                    if not pending.done():
                        pending.cancel()
                await asyncio.gather(work, watcher, return_exceptions=True)
        except Reject as exc:
            data = rest.failure(exc.code)
            if path == "/mcp" and exc.code == "invalid_json":
                data = mcp.error(None, -32700, "parse_error")[1]
            await deliver(exc.status, encode(data))
        except TimeoutError:
            if not started:
                await deliver(504, encode(rest.failure("deadline", True)))
        finally:
            self.requests.discard(task)

    async def lifespan(self, receive: Receive, send: Send) -> None:
        if (await receive())["type"] != "lifespan.startup":
            raise RuntimeError("invalid_lifecycle")
        await send({"type": "lifespan.startup.complete"})
        await receive()
        self.gate.ready = False
        if self.requests:
            _, pending = await asyncio.wait(self.requests, timeout=5)
            for task in pending:
                task.cancel()
            if pending and (await asyncio.wait(pending, timeout=2))[1]:
                await send({"type": "lifespan.shutdown.failed", "message": "cleanup_timeout"})
                return
        await send({"type": "lifespan.shutdown.complete"})


def loopback(port: int) -> tuple[uvicorn.Server, str]:
    app, secret = create(port)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            access_log=False,
            log_level="error",
            ws="none",
            limit_concurrency=64,
            backlog=64,
            timeout_keep_alive=2,
            timeout_graceful_shutdown=7,
            lifespan="on",
        )
    )
    return server, secret


def create(port: int) -> tuple[App, str]:
    secret = secrets.token_urlsafe(32)
    return App(port, secret, Gateway(load(), LocalGrants())), secret
