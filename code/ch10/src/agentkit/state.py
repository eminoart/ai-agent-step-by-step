"""실행 상태: 어디까지 했는지를 통째로 저장할 수 있게 모은다."""

from typing import Any

from pydantic import BaseModel, Field

from agentkit.llm import Message, Reply, ToolCall, Usage
from agentkit.tools import ToolResult


class RunState(BaseModel):
    system: str
    messages: list[Message]
    # 모델이 요청했고 아직 실행하지 않은 도구
    pending: list[ToolCall] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    model_calls: int = 0
    # running, done, 또는 멈춘 까닭
    status: str = "running"
    note: str = ""
    # 업무나 뒤 장의 장치가 적어 두는 값(JSON으로 저장되는 것만)
    meta: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def start(cls, system: str, question: str, **meta: Any) -> "RunState":
        message = Message(role="user", text=question)
        return cls(system=system, messages=[message], meta=meta)

    def add_reply(self, reply: Reply) -> None:
        self.messages.append(reply.message)
        self.pending = list(reply.message.calls)
        self.usage = self.usage + reply.usage
        self.model_calls += 1

    def finish_call(self, call: ToolCall, result: ToolResult) -> None:
        """결과를 적고 나서 남은 요청에서 뺀다."""
        self.messages.append(Message(
            role="tool", call_id=call.id, name=call.name,
            **result.model_dump(),
        ))
        self.pending = [c for c in self.pending if c.id != call.id]

    def finished_calls(self) -> list[tuple[ToolCall, Message]]:
        """끝난 도구 요청과 결과를 실행한 순서대로."""
        calls = {c.id: c for m in self.messages for c in m.calls}
        return [
            (calls[m.call_id], m) for m in self.messages if m.role == "tool"
        ]

    @property
    def answer(self) -> str:
        """끝까지 간 실행의 답. 멈춘 실행은 빈 글."""
        return self.messages[-1].text if self.status == "done" else ""
