"""직접 쓴 once로 문자를 보낸다. 셋째 주문은 보낸 뒤 답이 끊긴다."""

import asyncio

from agentkit.effects import NoAnswer
from agentkit.llm import ToolCall
from agentkit.state import RunState
from agentkit.tools import ToolResult
from mulpure.tasks.notice_once import once

sent: list[str] = []


async def send(call: ToolCall, state: RunState) -> ToolResult:
    sent.append(call.args["order_no"])
    if call.args["order_no"] == "MO-3":
        raise NoAnswer()
    return ToolResult(text=f"{len(sent)}번째 문자로 보냄")


async def main() -> None:
    dispatch = once(send, {})
    state = RunState.start("", "")
    # 요청 번호(c1, c2 …)는 모델이 부를 때마다 새로 생긴다
    orders = ["MO-1", "MO-1", "MO-2", "MO-3", "MO-3"]
    for number, order_no in enumerate(orders, 1):
        args = {"order_no": order_no, "kind": "배송 지연"}
        call = ToolCall(id=f"c{number}", name="send_notice", args=args)
        try:
            text = (await dispatch(call, state)).text
        except NoAnswer:
            text = "답이 끊김"
        print(f"{call.id} {order_no}: {text}")
    print("실제로 나간 문자:", ", ".join(sent))


if __name__ == "__main__":
    asyncio.run(main())
