"""다른 언어의 서버에 붙는 쪽을 감싼다. mcp_client.py는 그대로 둔다."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from typing import Any

import httpx2
from mcp.shared.exceptions import MCPError

from agentkit.effects import NoAnswer, need_key
from agentkit.loop import StopRun, Watch
from agentkit.mcp_client import Server, mcp_tools
from agentkit.state import RunState
from agentkit.tools import Effect, Tool, ToolResult

KEY = "idempotency_key"


def stop_on_error(tool: Tool) -> Tool:
    """서버 오류와 시간 초과를 루프가 아는 멈춤으로 바꾼다."""

    async def run(args: dict[str, Any]) -> ToolResult:
        try:
            return await tool.run(args)
        except (MCPError, StopRun) as error:
            if tool.effect == "write":
                # 실패가 아니라 모름. run_once가 결과를 물어본다
                raise NoAnswer() from error
            raise StopRun("server_error", tool.name) from error

    return replace(tool, run=run)


async def with_remote(
    state: RunState,
    server: Server,
    effects: Mapping[str, Effect],
    work: Callable[[list[Tool]], Awaitable[Any]],
    save: Watch | None = None,
    **options: Any,
) -> RunState:
    """서버에 붙어 work를 한다. 연결이 끊겨도 이어 할 수 있게 멈춘다."""
    finished = False
    try:
        async with mcp_tools(server, effects, **options) as tools:
            await work([stop_on_error(tool) for tool in tools])
            finished = True
    except* (MCPError, httpx2.TransportError):
        # HTTP 연결이 끊기면 도구가 아니라 연결 전체가 예외로 끝난다
        if not finished:  # 일을 마치고 닫다가 끊긴 것은 상관없음
            waiting = state.pending[0].name if state.pending else ""
            reading = not waiting or effects.get(waiting) == "read"
            state.status = "server_error" if reading else "check_needed"
            state.note = f"연결이 끊김 {waiting}".strip()
            if save:
                save(state)
    return state


def with_key(tool: Tool) -> Tool:
    """멱등성 키를 모델에게 보이지 않고, 부를 때 코드가 채운다."""
    schema = tool.spec.parameters
    shown = {
        **schema,
        "properties": {
            name: value for name, value in schema["properties"].items()
            if name != KEY
        },
        "required": [n for n in schema["required"] if n != KEY],
    }

    async def run(args: dict[str, Any]) -> ToolResult:
        return await tool.run({**args, KEY: need_key()})

    spec = tool.spec.model_copy(update={"parameters": shown})
    return replace(tool, spec=spec, run=run)
