"""에이전트 루프: 남은 도구를 실행하고, 없으면 모델을 부른다."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from uuid import uuid4

from agentkit.llm import LLM, Message, Request, ToolCall
from agentkit.state import RunState
from agentkit.tools import Tool, ToolResult, failed

# 도구를 실행하는 하나뿐인 길. 뒤 장의 장치는 이것을 감싼다
Dispatch = Callable[[ToolCall, RunState], Awaitable[ToolResult]]
Watch = Callable[[RunState], None]
# 모델에 보낼 메시지를 손본다. 상태에 남는 기록은 그대로
Prepare = Callable[[list[Message]], list[Message]]


class StopRun(Exception):
    """dispatch 안에서 실행 전체를 멈춘다. 요청은 남겨 둔다."""

    def __init__(self, reason: str, note: str = ""):
        super().__init__(reason, note)
        self.reason = reason
        self.note = note


@dataclass(frozen=True)
class Limits:
    max_model_calls: int = 10
    max_same_calls: int = 2


def make_dispatch(tools: Sequence[Tool]) -> Dispatch:
    by_name = tools_by_name(tools)

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        if call.name not in by_name:
            names = ", ".join(by_name)
            return failed(f"없는 도구: {call.name}. 있는 도구: {names}")
        return await by_name[call.name].run(call.args)

    return dispatch


async def run_agent(
    state: RunState,
    llm: LLM,
    tools: Sequence[Tool],
    dispatch: Dispatch | None = None,
    limits: Limits = Limits(),
    watch: Watch | None = None,
    prepare: Prepare | None = None,
) -> RunState:
    dispatch = dispatch or make_dispatch(tools)
    # 기록과 상한이 실행을 가리킬 이름. 모델에는 보내지 않음
    state.meta.setdefault("run_id", f"run-{uuid4().hex[:12]}")
    state.status, state.note = "running", ""
    while state.status == "running":
        if state.pending:
            await run_next_tool(state, dispatch, limits)
        elif state.model_calls >= limits.max_model_calls:
            state.status = "max_model_calls"
        else:
            await ask_model(state, llm, tools, prepare)
        if watch:
            watch(state)  # 한 걸음마다 상태를 넘김
    return state


async def ask_model(
    state: RunState,
    llm: LLM,
    tools: Sequence[Tool],
    prepare: Prepare | None = None,
) -> None:
    messages = list(state.messages)
    reply = await llm.ask(Request(
        system=state.system,
        messages=prepare(messages) if prepare else messages,
        tools=[tool.spec for tool in tools],
    ))
    state.add_reply(reply)
    if not reply.finished:
        state.status = "incomplete_reply"  # 끊긴 답과 요청은 쓰지 않음
    elif not state.pending:
        state.status = "done" if reply.message.text else "empty_reply"


async def run_next_tool(
    state: RunState, dispatch: Dispatch, limits: Limits
) -> None:
    call = state.pending[0]
    if times_done(state, call) >= limits.max_same_calls:
        state.status = "repeated_call"
        state.note = f"{call.name} {call.args}"
        return
    try:
        result = await dispatch(call, state)
    except StopRun as stop:
        state.status, state.note = stop.reason, stop.note
        return
    state.finish_call(call, result)


def times_done(state: RunState, call: ToolCall) -> int:
    return sum(
        (done.name, done.args) == (call.name, call.args)
        for done, _ in state.finished_calls()
    )


def tools_by_name(tools: Sequence[Tool]) -> dict[str, Tool]:
    """이름이 겹치면 시작할 때 멈춘다. 나중 도구가 가로채지 못한다."""
    names = [tool.name for tool in tools]
    twice = {name for name in names if names.count(name) > 1}
    if twice:
        raise ValueError(f"도구 이름이 겹침: {', '.join(sorted(twice))}")
    return dict(zip(names, tools))
