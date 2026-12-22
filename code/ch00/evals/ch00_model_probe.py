"""기본 모델 고르기: 도구 호출이 되는지만 본다(업무 점수는 안 봄)."""

import asyncio
import statistics
import sys

from agentkit.llm import (
    GeminiLLM, Message, Request, ToolSpec, Usage, cost_usd
)

TRIALS = 20
TOOL = ToolSpec(
    name="get_stock",
    description="상품 번호와 창고로 재고를 본다.",
    parameters={
        "type": "object",
        "properties": {
            "sku": {"type": "string"},
            "warehouse": {"type": "string", "enum": ["매장", "남부 창고"]},
        },
        "required": ["sku", "warehouse"],
    },
)
QUESTION = "MP-1001의 매장 재고와 MP-1002의 남부 창고 재고를 알려 줘."
WANTED = {("MP-1001", "매장"): 13, ("MP-1002", "남부 창고"): 58}


async def probe(llm: GeminiLLM) -> tuple[bool, bool, float, float]:
    messages = [Message(role="user", text=QUESTION)]
    first = await llm.ask(Request(messages=messages, tools=[TOOL]))
    calls = first.message.calls
    asked = {(c.args.get("sku"), c.args.get("warehouse")) for c in calls}
    messages.append(first.message)
    for call in calls:
        key = (call.args.get("sku"), call.args.get("warehouse"))
        messages.append(Message(
            role="tool", call_id=call.id, name=call.name,
            text=f'{{"stock": {WANTED.get(key, 0)}}}',
        ))
    second = await llm.ask(Request(messages=messages, tools=[TOOL]))
    answered = all(str(n) in second.message.text for n in WANTED.values())
    seconds = first.seconds + second.seconds
    usage: Usage = first.usage + second.usage
    return (
        asked == set(WANTED), answered, seconds,
        cost_usd(usage, llm.model),
    )


async def main() -> None:
    for model in sys.argv[1:]:
        llm = GeminiLLM(model)
        rows = await asyncio.gather(*(probe(llm) for _ in range(TRIALS)))
        print(
            f"{model}: 병렬 요청 {sum(r[0] for r in rows)}/{TRIALS}, "
            f"답 {sum(r[1] for r in rows)}/{TRIALS}, "
            f"시간 중앙값 {statistics.median(r[2] for r in rows):.1f}초, "
            f"1,000번 비용 ${statistics.mean(r[3] for r in rows)*1000:.2f}"
        )


asyncio.run(main())
