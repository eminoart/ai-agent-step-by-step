"""가짜 모델: 환불 도구의 결과를 보고 정해진 답으로 끝맺는다.

거절한 까닭은 사람이 그때그때 적어 저장한 응답을 다시 볼 수 없다.
"""

from agentkit.llm import Message, Reply, Request, Usage


class ClosingLLM:
    model = "가짜 모델"

    async def ask(self, request: Request) -> Reply:
        last = request.messages[-1]
        if last.role != "tool" or last.name != "refund":
            raise ValueError("환불 도구의 결과를 받은 뒤에만 쓰는 가짜 모델")
        text = (
            f"환불하지 않았습니다. {last.text}\n결론: 환불 안 함"
            if last.is_error else
            f"환불했습니다. {last.text}\n결론: 환불함"
        )
        return Reply(
            message=Message(role="model", text=text, provider="fake"),
            usage=Usage(input=10, output=5), model=self.model, seconds=0.0,
        )
