"""MCP 서버의 도구를 1장의 Tool로 바꾼다. 루프는 차이를 모른다."""

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Any

from mcp import Client, StdioServerParameters
from mcp.client.oauth import BearerAuth
from mcp.server import MCPServer
from mcp.types import TextContent
from mcp.types import Tool as McpTool

from agentkit.llm import ToolSpec
from agentkit.loop import StopRun
from agentkit.tools import Effect, Source, Tool, ToolResult

# 실행할 명령(stdio), 주소(HTTP), 서버 객체(테스트)
Server = StdioServerParameters | str | MCPServer


@asynccontextmanager
async def mcp_tools(
    server: Server,
    effects: Mapping[str, Effect],
    source: Source = "internal",
    timeout: float = 30,
    token: Callable[[], Awaitable[str]] | None = None,
) -> AsyncIterator[list[Tool]]:
    """연결이 열려 있는 동안 쓸 수 있는 도구 목록.

    effects는 연결하는 쪽이 적는다. 서버가 보낸 표시는 참고만 하고,
    적지 않은 도구는 바꾸는 일로 본다.
    token은 요청을 보낼 때마다 불러 그때의 토큰을 붙인다(HTTP만).
    """
    auth = BearerAuth(token) if token else None
    async with Client(
        server, read_timeout_seconds=timeout, auth=auth
    ) as client:
        listed = await client.list_tools()
        yield [
            as_tool(client, item, effects.get(item.name, "write"), source)
            for item in listed.tools
        ]


def as_tool(
    client: Client, item: McpTool, effect: Effect, source: Source
) -> Tool:
    async def run(args: dict[str, Any]) -> ToolResult:
        result = await client.call_tool(item.name, args)
        text = "\n".join(
            block.text for block in result.content
            if isinstance(block, TextContent)
        )
        # 서버가 예상하지 못한 예외는 내용 없이 이 한 줄로만 옴
        if result.is_error and text == f"Error executing tool {item.name}":
            raise StopRun("server_error", item.name)
        return ToolResult(
            text=text, source=source, is_error=bool(result.is_error)
        )

    spec = ToolSpec(
        name=item.name,
        description=item.description or "",
        parameters=item.input_schema,
    )
    return Tool(spec=spec, run=run, effect=effect, source=source)
