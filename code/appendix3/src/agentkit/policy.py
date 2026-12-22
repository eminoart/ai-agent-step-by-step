"""정책 검사: 바꾸는 도구는 회사 규칙을 지나야 실행된다."""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.state import RunState
from agentkit.tools import Tool, ToolResult, describe, failed


@dataclass(frozen=True)
class Decision:
    kind: Literal["allow", "ask", "deny"]
    reason: str  # 사람이나 모델이 읽을 까닭. 코드가 만든 문장


Rule = Callable[[ToolCall, RunState], Decision]
# 승인을 받아 실행하는 길. 정책 판과 까닭을 함께 받는다
Approval = Callable[
    [ToolCall, RunState, str, Decision], Awaitable[ToolResult]
]


@dataclass(frozen=True)
class Policy:
    version: str  # 규칙을 고치면 함께 바꾼다
    rules: Mapping[str, Rule]  # 바꾸는 도구 이름과 그 규칙

    def check(self, call: ToolCall, state: RunState) -> Decision:
        if call.name not in self.rules:
            return Decision("deny", f"{call.name}에 정한 규칙이 없음")
        try:
            return self.rules[call.name](call, state)
        except ValidationError as error:
            return Decision("deny", describe(error))


def with_policy(
    inner: Dispatch,
    tools: Sequence[Tool],
    policy: Policy,
    approval: Approval,
) -> Dispatch:
    """그냥 실행할지, 승인을 받을지, 거절할지 가른다."""
    writes = {tool.name for tool in tools if tool.effect == "write"}

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        if call.name not in writes:
            return await inner(call, state)
        decision = policy.check(call, state)
        if decision.kind == "deny":
            return failed(f"정책에 맞지 않아 실행하지 않음: {decision.reason}")
        if decision.kind == "ask":
            return await approval(call, state, policy.version, decision)
        return await inner(call, state)

    return dispatch
