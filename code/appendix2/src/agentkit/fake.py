"""가짜 모델: 정해진 답과 도구 요청을 차례로 낸다. 장치만 시험할 때."""

from typing import Any

from agentkit.llm import Message, Reply, Request, ToolCall, Usage

# 글이면 답, 목록이면 (도구 이름, 인자)의 요청들
Turn = str | list[tuple[str, dict[str, Any]]]


class ScriptedLLM:
    model = "가짜 모델"

    def __init__(self, *turns: Turn, repeat_last: bool = False):
        self.turns = list(turns)
        self.repeat_last = repeat_last
        self.requests: list[Request] = []  # 모델로 나간 내용

    async def ask(self, request: Request) -> Reply:
        self.requests.append(request.model_copy(deep=True))
        index = len(self.requests) - 1
        if self.repeat_last:
            index = min(index, len(self.turns) - 1)
        turn = self.turns[index]
        if isinstance(turn, str):
            message = Message(role="model", text=turn, provider="fake")
        else:
            calls = [
                ToolCall(id=f"c{len(self.requests)}-{i}", name=n, args=a)
                for i, (n, a) in enumerate(turn)
            ]
            message = Message(role="model", calls=calls, provider="fake")
        return Reply(
            message=message, usage=Usage(input=10, output=5),
            model=self.model, seconds=0.0,
        )
