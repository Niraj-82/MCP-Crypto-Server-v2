"""G8 transport for an explicitly bound loopback peer.

No DNS, proxy, redirect, credential or external destination path.
"""

import asyncio
from contextlib import suppress

import h11

from mcp_crypto.application.market_data import Permit, Transient, Unavailable

LIMIT = 2 * 1024 * 1024


class Peer:
    def __init__(self, port: int):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("invalid_peer")
        self.port = port
        self.connection = h11.Connection(h11.CLIENT, max_incomplete_event_size=16384)
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.lock = asyncio.Lock()

    async def close(self) -> None:
        writer = self.writer
        self.reader = self.writer = None
        if writer:
            writer.close()
            with suppress(OSError):
                await writer.wait_closed()

    async def request(self, permit: Permit) -> bytes:
        async with self.lock:
            try:
                if self.writer is None:
                    self.reader, self.writer = await asyncio.open_connection("127.0.0.1", self.port)
                    self.connection = h11.Connection(h11.CLIENT, max_incomplete_event_size=16384)
                conn = self.connection
                request = conn.send(
                    h11.Request(
                        method="GET",
                        target="/ticker",
                        headers=[
                            ("host", f"127.0.0.1:{self.port}"),
                            ("accept-encoding", "identity"),
                            ("x-permit", str(permit.number)),
                        ],
                    )
                )
                end = conn.send(h11.EndOfMessage())
                assert request is not None and end is not None and self.reader is not None
                permit.consume()
                self.writer.write(request + end)
                await self.writer.drain()
                body = bytearray()
                while True:
                    event = conn.next_event()
                    if event is h11.NEED_DATA:
                        chunk = await self.reader.read(8192)
                        if not chunk:
                            raise Transient()
                        conn.receive_data(chunk)
                    elif isinstance(event, h11.Response):
                        headers = dict(event.headers)
                        if event.status_code == 429:
                            floor = headers.get(b"retry-after", b"")
                            if not floor.isdigit() or len(floor) > 6:
                                raise Transient(float("inf"))
                            raise Transient(max(1, int(floor)))
                        if event.status_code in (502, 503, 504):
                            raise Transient()
                        if (
                            event.status_code != 200
                            or len(headers) != len(event.headers)
                            or headers.get(b"content-encoding", b"identity") != b"identity"
                            or headers.get(b"content-type") != b"application/json"
                            or int(headers.get(b"content-length", b"0")) > LIMIT
                        ):
                            raise Unavailable("invalid_response")
                    elif isinstance(event, h11.Data):
                        if len(body) + len(event.data) > LIMIT:
                            raise Unavailable("body_limit")
                        body.extend(event.data)
                    elif isinstance(event, h11.EndOfMessage):
                        if event.headers or conn.trailing_data[0]:
                            raise Unavailable("invalid_response")
                        if conn.their_state is h11.DONE and conn.our_state is h11.DONE:
                            conn.start_next_cycle()
                        else:
                            await self.close()
                        return bytes(body)
                    else:
                        raise Unavailable("invalid_response")
            except BaseException as exc:
                await self.close()
                if isinstance(exc, OSError):
                    raise Transient() from None
                if isinstance(exc, (ValueError, h11.ProtocolError)):
                    raise Unavailable("invalid_response") from None
                raise
