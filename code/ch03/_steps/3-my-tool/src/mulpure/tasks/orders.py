"""3장: 주문과 배송을 조회해 답하기."""

import argparse
import asyncio
import re
import sys
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

from mcp import StdioServerParameters

import mulpure
from agentkit.llm import LLM
from agentkit.loop import Dispatch, Watch, make_dispatch, run_agent
from agentkit.mcp_client import Server, mcp_tools
from agentkit.recorder import ask_llm
from agentkit.redact import redact, with_redaction
from agentkit.state import RunState
from agentkit.tools import Effect, Tool
from mulpure.db import fresh_db
from mulpure.local import shipping_api
from mulpure.tasks.stock import show_step

SYSTEM = f"""\
너는 물푸레살림 고객지원팀을 도와 주문과 배송 문의에 답한다.
오늘은 {mulpure.TODAY}이다. 도구로 확인한 내용으로만 답한다.
- 질문 앞에 적힌 고객의 주문만 안내한다. 다른 고객의 주문은 확인 불가다.
- 취소되거나 반품된 주문은 배송 상태보다 주문 상태를 먼저 답한다.
- 반품은 배송완료된 날부터 7일 뒤까지 신청할 수 있다.
- 전화번호, 메일 주소, 주소는 알려 주지 않는다. 물으면 확인 불가다.
짧게 답하고, 마지막 줄에 '결론: '과 질문에 맞는 값 하나만 적는다.
- 날짜(예: 2026-01-31), 개수나 금액(숫자), 물건을 둔 장소
- 상태는 도구에 나온 주문 상태 그대로. 되는지 물으면 가능이나 불가
- 확인할 수 없으면 확인 불가"""

ORDER_EFFECTS: dict[str, Effect] = {
    "find_orders": "read", "get_order": "read",
    "count_pieces": "read",
}
SHIPPING_EFFECTS: dict[str, Effect] = {"get_shipment": "read"}


def stdio_server(module: str, env: dict[str, str]) -> Server:
    """서버를 자식 프로세스로 띄우는 명령. env는 PATH, HOME 같은 기본값에 더해진다."""
    return StdioServerParameters(
        command=sys.executable, args=["-m", module], env=env
    )


@asynccontextmanager
async def order_tools(
    orders: Server, shipping: Server
) -> AsyncIterator[list[Tool]]:
    async with (
        mcp_tools(orders, ORDER_EFFECTS) as order_side,
        mcp_tools(shipping, SHIPPING_EFFECTS) as shipping_side,
    ):
        yield order_side + shipping_side


async def answer_orders(
    customer_id: str,
    question: str,
    llm: LLM,
    tools: Sequence[Tool],
    dispatch: Dispatch | None = None,
    watch: Watch | None = None,
) -> RunState:
    dispatch = dispatch or with_redaction(make_dispatch(tools))
    text = f"[고객 {customer_id}] {redact(question)}"
    state = RunState.start(SYSTEM, text, customer_id=customer_id)
    return await run_agent(state, llm, tools, dispatch, watch=watch)


def read_conclusion(text: str) -> float | str:
    lines = re.findall(r"결론\W*:\W*(.+)", text)
    if not lines:
        return "형식 없음"
    value = lines[-1].strip(" .*").replace(",", "")
    if re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    number = re.match(r"(\d+) ?(건|원|개|묶음)?$", value)
    return float(number[1]) if number else value


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("customer_id")
    parser.add_argument("question")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    fresh_db("mulpure.db").close()
    llm = ask_llm("recordings/ch03-ask.jsonl", args.question, args.live)
    with shipping_api() as env:
        orders = stdio_server(
            "mulpure.servers.orders", {"MULPURE_DB": "mulpure.db"}
        )
        shipping = stdio_server("mulpure.servers.shipping", env)
        async with order_tools(orders, shipping) as tools:
            print("받은 도구:", ", ".join(tool.name for tool in tools))
            await answer_orders(
                args.customer_id, args.question, llm, tools,
                watch=show_step,
            )


if __name__ == "__main__":
    asyncio.run(main())
