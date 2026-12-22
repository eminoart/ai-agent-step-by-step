"""모델이 돌려주는 것은 답이 아니라 도구 요청이다."""

import asyncio

from agentkit.llm import GeminiLLM, Message, Request
from mulpure.db import fresh_db
from mulpure.tasks.stock import SYSTEM, stock_tools


async def main() -> None:
    llm = GeminiLLM()
    tools = {tool.name: tool for tool in stock_tools(fresh_db())}
    question = "MP-1026 매장에서 지금 몇 개 팔 수 있어요?"
    reply = await llm.ask(Request(
        system=SYSTEM,
        messages=[Message(role="user", text=question)],
        tools=[tool.spec for tool in tools.values()],
    ))
    print("글:", repr(reply.message.text))
    for call in reply.message.calls:
        print("요청:", call.name, call.args)
        # 여기까지 실행된 것은 없음. 실행은 우리 코드가 함
        result = await tools[call.name].run(call.args)
        print("실행 결과:", result.text)


if __name__ == "__main__":
    asyncio.run(main())
