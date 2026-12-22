"""에이전트 루프: 모델이 도구를 더 찾지 않을 때까지 되풀이한다."""

from collections.abc import Awaitable, Callable, Sequence

from agentkit.llm import LLM, Request, ToolCall
from agentkit.state import RunState
from agentkit.tools import Tool, ToolResult, failed

Dispatch = Callable[[ToolCall, RunState], Awaitable[ToolResult]]


def make_dispatch(tools: Sequence[Tool]) -> Dispatch:
    by_name = {tool.name: tool for tool in tools}

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        if call.name not in by_name:
            names = ", ".join(by_name)
            return failed(f"없는 도구: {call.name}. 있는 도구: {names}")
        return await by_name[call.name].run(call.args)

    return dispatch


async def run_agent(
    state: RunState, llm: LLM, tools: Sequence[Tool]
) -> RunState:
    dispatch = make_dispatch(tools)
    while state.status == "running":
        if state.pending:
            call = state.pending[0]
            state.finish_call(call, await dispatch(call, state))
            continue
        state.add_reply(await llm.ask(Request(
            system=state.system,
            messages=state.messages,
            tools=[tool.spec for tool in tools],
        )))
        if not state.pending:
            state.status = "done"
    return state
