"""직접 써 보기: 배송 지연 문자를 한 번만 보낸다."""

from agentkit.effects import NoAnswer
from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.state import RunState
from agentkit.tools import ToolResult, failed


def notice_key(call: ToolCall) -> str:
    return f"{call.args['order_no']}/{call.args['kind']}"


def once(inner: Dispatch, notes: dict[str, str]) -> Dispatch:
    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        key = notice_key(call)
        if key in notes:
            return ToolResult(text=f"다시 보내지 않음: {notes[key]}")
        notes[key] = "보내는 중. 갔는지 확인 필요"
        try:
            result = await inner(call, state)
        except NoAnswer:
            return failed(notes[key])
        notes[key] = result.text
        return result

    return dispatch
