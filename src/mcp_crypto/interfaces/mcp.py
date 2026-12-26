"""Modern SDK server. The enclosing transport owns admission, cancellation and delivery."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import anyio
from mcp import types
from mcp.server import Server, ServerRequestContext
from mcp.server.runner import modern_on_request
from mcp.shared.dispatcher import CallOptions
from mcp.shared.exceptions import MCPError
from mcp.shared.inbound import InboundLadderRejection, classify_inbound_request
from mcp.shared.transport_context import TransportContext
from pydantic import ValidationError

from mcp_crypto.application.ports import Denied, Grant

from .rest import INPUTS, OUTPUTS, Invalid, Service, failure

VERSION = "2026-07-28"


@dataclass
class Exchange:
    request_id: int | str
    transport: TransportContext
    can_send_request: bool = False
    message_metadata: None = None
    progress_token: None = None
    cancel_requested: anyio.Event = field(default_factory=anyio.Event)

    async def send_raw_request(
        self, method: str, params: Mapping[str, Any] | None, opts: CallOptions | None = None
    ) -> dict[str, Any]:
        raise RuntimeError("no_backchannel")

    async def notify(
        self, method: str, params: Mapping[str, Any] | None, opts: CallOptions | None = None
    ) -> None:
        raise RuntimeError("no_notifications")

    async def progress(
        self, progress: float, total: float | None = None, message: str | None = None
    ) -> None:
        raise RuntimeError("no_progress")


def tools() -> list[types.Tool]:
    return [
        types.Tool(
            name=name,
            description="Read synthetic fixture data using " + name,
            input_schema=model.model_json_schema(),
            output_schema=OUTPUTS[name].json_schema(),
            annotations=types.ToolAnnotations(
                read_only_hint=True,
                destructive_hint=False,
                idempotent_hint=True,
                open_world_hint=False,
            ),
        )
        for name, model in INPUTS.items()
    ]


def server(service: Service) -> Server[Grant]:
    async def list_tools(
        ctx: ServerRequestContext[Grant], params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        if params and params.cursor is not None:
            raise MCPError(code=-32602, message="invalid_cursor")
        return types.ListToolsResult(tools=tools())

    async def call(
        ctx: ServerRequestContext[Grant], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        name = params.name
        if name not in INPUTS:
            raise MCPError(code=-32602, message="unknown_tool")
        try:
            payload = service.execute(name, params.arguments or {}, ctx.lifespan_context)
        except Invalid as exc:
            payload = failure(str(exc))
        except Denied:
            payload = failure("source_denied")
        except Exception:
            payload = failure("internal_error")
        OUTPUTS[name].validate_json(json.dumps(payload))
        return types.CallToolResult(
            content=[types.TextContent(text=json.dumps(payload, separators=(",", ":")))],
            structured_content=payload,
            is_error=payload["result"]["status"] == "error",
        )

    return Server(
        "mcp-crypto",
        version="0.2.0",
        on_list_tools=list_tools,
        on_call_tool=call,
        get_tool_input_schema=lambda name: (
            INPUTS[name].model_json_schema() if name in INPUTS else None
        ),
    )


def error(request_id: int | str | None, code: int, message: str) -> tuple[int, dict[str, Any]]:
    detail: dict[str, Any] = {"code": code, "message": message}
    if code == -32022:
        detail["data"] = {"supported": [VERSION]}
    return (
        404 if code == -32601 else 400 if code != -32603 else 500,
        {"jsonrpc": "2.0", "id": request_id, "error": detail},
    )


async def dispatch(
    sdk: Server[Grant], grant: Grant, body: dict[str, Any], headers: dict[str, str] | None
) -> tuple[int, dict[str, Any]]:
    try:
        req = types.JSONRPCRequest.model_validate(body)
        if set(body) - {"id", "params", "method", "jsonrpc"} or type(req.id) not in (str, int):
            raise ValueError
    except ValueError:
        return error(None, -32600, "invalid_request")
    if headers is not None and not headers.get("mcp-protocol-version"):
        return error(req.id, -32020, "missing_version")
    route = classify_inbound_request(body, headers=headers, supported_modern_versions=(VERSION,))
    if isinstance(route, InboundLadderRejection):
        return error(req.id, route.code, "invalid_envelope")
    if req.method not in {"server/discover", "tools/list", "tools/call"}:
        return error(req.id, -32601, "method_not_found")
    params = req.params or {}
    allowed = {"_meta"} | (
        {"name", "arguments"}
        if req.method == "tools/call"
        else {"cursor"}
        if req.method == "tools/list"
        else set()
    )
    if set(params) - allowed or (
        "arguments" in params and not isinstance(params["arguments"], dict)
    ):
        return error(req.id, -32602, "invalid_params")
    ctx = Exchange(
        req.id,
        TransportContext(
            kind="stdio" if headers is None else "streamable-http", can_send_request=False
        ),
    )
    try:
        result = await modern_on_request(sdk, grant)(ctx, req.method, req.params)
    except ValidationError:
        return error(req.id, -32602, "invalid_params")
    except MCPError as exc:
        return error(req.id, exc.error.code, "invalid_request")
    except Exception:
        return error(req.id, -32603, "internal_error")
    return 200, {"jsonrpc": "2.0", "id": req.id, "result": result}
