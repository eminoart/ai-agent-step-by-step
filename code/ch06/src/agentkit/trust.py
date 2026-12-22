"""출처에 따른 제한: 외부 글을 읽은 실행이 할 수 있는 일을 줄인다."""

from collections.abc import Callable, Mapping, Sequence

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.state import RunState
from agentkit.tools import Tool, ToolResult, failed

# 거절할 까닭을 돌려준다. 빈 글이면 허락
Check = Callable[[ToolCall, RunState], str]


def always(call: ToolCall, state: RunState) -> str:
    return ""


def read_outside(state: RunState) -> bool:
    """회사 밖 사람이 쓴 글이 이 실행에 들어왔는가."""
    return any(message.source == "external" for message in state.messages)


def with_trust(
    inner: Dispatch, tools: Sequence[Tool], allowed: Mapping[str, Check]
) -> Dispatch:
    """외부 글을 읽은 뒤에는 allowed에 적은 일만 하게 한다."""
    outside = {tool.name for tool in tools if tool.source == "external"}

    def refuse(call: ToolCall, state: RunState) -> str:
        if call.name in outside:
            return ""
        if call.name not in allowed:
            return f"외부 글을 읽은 실행은 {call.name}을(를) 쓸 수 없음"
        return allowed[call.name](call, state)

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        reason = ""
        if read_outside(state):
            reason = refuse(call, state)
        elif call.name in outside:
            # 읽기 전에 이미 한 일도 같은 규칙으로 본다
            before = [refuse(done, state) for done, _ in
                      state.finished_calls()]
            if any(before):
                reason = "이미 연 자료 때문에 이 실행에서는 외부 글을 못 읽음"
        if reason:
            return failed(reason)
        return await inner(call, state)

    return dispatch
