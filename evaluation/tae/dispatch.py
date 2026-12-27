"""Task-local MCP boundary. The scripted client receives only tools, arguments and results."""

import json
from dataclasses import dataclass

from mcp import Client, types
from mcp.server import Server, ServerRequestContext
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError

from mcp_crypto.application.ports import Denied, Grants
from mcp_crypto.interfaces import mcp, rest
from mcp_crypto.runtime.config import LocalGrants

from .oracle import Record
from .schema import Case, Task, digest
from .strategies import Read, Strategy, check_scope, execute

TOOLS = ("get_ticker", "get_ohlcv", "compare_quotes")
MAX_CALLS = 2
MAX_INPUT = 65536
MAX_OUTPUT = 262144


def _normalize(name: str, arguments: Record) -> Record:
    model = rest.INPUTS[name].model_validate(arguments)
    return model.model_dump(mode="json")


def reject(task: Task, name: str, args: Record) -> str | None:
    if name not in TOOLS or name != task.tool:
        return "wrong_tool"
    if "checkpoint_id" in args and not isinstance(args["checkpoint_id"], str):
        return "wrong_checkpoint"
    try:
        check_scope(task, name, args.get("checkpoint_id"))
    except ValueError as exc:
        return str(exc)
    try:
        if len(json.dumps(args, allow_nan=False).encode()) > MAX_INPUT:
            return "input_too_large"
        if _normalize(name, args) != _normalize(name, task.intent):
            return "wrong_arguments"
    except (ValidationError, ValueError, TypeError, RecursionError, OverflowError):
        return "invalid_arguments"
    return None


@dataclass
class Session:
    case: Case
    strategy: Strategy
    grants: Grants = LocalGrants()
    calls: int = 0
    reads: int = 0
    evidence: Read | None = None

    def server(self) -> Server[None]:
        catalogue = [tool for tool in mcp.tools() if tool.name in TOOLS]

        async def discover(
            ctx: ServerRequestContext[None], params: types.PaginatedRequestParams | None
        ) -> types.ListToolsResult:
            if params and params.cursor is not None:
                raise MCPError(code=-32602, message="invalid_cursor")
            return types.ListToolsResult(tools=catalogue)

        async def call(
            ctx: ServerRequestContext[None], params: types.CallToolRequestParams
        ) -> types.CallToolResult:
            self.calls += 1
            self.evidence = None
            name = params.name
            error = (
                "budget_exhausted"
                if self.calls > MAX_CALLS
                else reject(self.case.task, name, params.arguments or {})
            )
            if error:
                payload = rest.failure(error)
            else:
                try:
                    if not self.grants.current().venues.issuperset(self.case.task.allowed_venues):
                        raise Denied()
                    self.reads += 1
                    self.evidence, payload = execute(self.case, self.strategy, self.grants)
                except Denied:
                    payload = rest.failure("source_denied")
                except Exception:
                    payload = rest.failure("execution_error")
            encoded = json.dumps(payload, separators=(",", ":"), allow_nan=False)
            if len(encoded.encode()) > MAX_OUTPUT:
                self.evidence = None
                payload = rest.failure("output_too_large")
                encoded = json.dumps(payload, separators=(",", ":"))
            if name in TOOLS:
                rest.OUTPUTS[name].validate_json(encoded)
            return types.CallToolResult(
                content=[types.TextContent(text=encoded)],
                structured_content=payload,
                is_error=payload["result"]["status"] == "error",
            )

        return Server(
            "tae-fixture",
            version="1",
            on_list_tools=discover,
            on_call_tool=call,
            get_tool_input_schema=lambda name: (
                rest.INPUTS[name].model_json_schema() if name in TOOLS else None
            ),
        )


async def discover(client: Client) -> str:
    listed = await client.list_tools()
    if client.protocol_version != mcp.VERSION or listed.next_cursor is not None:
        raise ValueError("unexpected discovery")
    if listed.tools != [tool for tool in mcp.tools() if tool.name in TOOLS]:
        raise ValueError("unexpected tools")
    return digest(listed.model_dump(mode="json", by_alias=True, exclude_none=True))


async def invoke(client: Client, name: str, args: Record) -> Record:
    result = await client.call_tool(name, args)
    payload = result.structured_content
    if (
        not isinstance(payload, dict)
        or len(result.content) != 1
        or not isinstance(result.content[0], types.TextContent)
        or json.loads(result.content[0].text) != payload
        or result.result_type != "complete"
        or result.is_error != (payload["result"]["status"] == "error")
    ):
        raise ValueError("invalid tool result")
    if name in TOOLS:
        rest.OUTPUTS[name].validate_json(json.dumps(payload))
    return payload
