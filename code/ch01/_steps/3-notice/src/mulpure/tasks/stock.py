"""1장: 재고 문의에 답하기."""

import argparse
import asyncio
from sqlite3 import Connection
from typing import Annotated

from pydantic import Field

from agentkit.llm import LLM, cost_usd
from agentkit.loop import Limits, Watch, run_agent
from agentkit.loop import make_dispatch, with_notice
from agentkit.recorder import ask_llm
from agentkit.state import RunState
from agentkit.tools import Tool, ToolError, tool
from mulpure.db import fresh_db

SYSTEM = """\
너는 생활용품 회사 물푸레살림의 매장 직원을 돕는다.
- 팔 수 있는 수량은 on_hand에서 reserved를 뺀 값이다.
- 창고를 말하지 않으면 매장, 북부 창고, 남부 창고를 모두 더한다.
- 확인하지 못한 수량은 짐작하지 않는다.
짧게 답하고, 마지막 줄에 팔 수 있는 수량을 '재고: 숫자'로 적는다.
확인할 수 없으면 '재고: 확인 불가'로 적는다."""


def stock_tools(db: Connection, totals: bool = True) -> list[Tool]:
    @tool(effect="read")
    def find_products(
        query: Annotated[str, Field(description="상품 이름에 든 낱말")],
    ) -> dict:
        """상품을 찾는다. 낱말이 이름이나 옵션에 모두 든 상품만 나온다."""
        words = query.split()
        where = " AND ".join(
            "name || ' ' || option_name LIKE ?" for _ in words
        )
        rows = db.execute(
            f"SELECT * FROM products WHERE {where or '0'} LIMIT 20",
            [f"%{word}%" for word in words],
        )
        return {"products": [dict(row) for row in rows]}

    @tool(effect="read")
    def get_stock(
        sku: Annotated[str, Field(description="상품 번호. 예: MP-1001")],
    ) -> dict:
        """상품 하나의 창고별 재고를 본다."""
        rows = db.execute(
            "SELECT warehouse, on_hand, reserved FROM stock WHERE sku = ?",
            [sku],
        ).fetchall()
        if not rows:
            raise ToolError(f"상품 번호 {sku}이(가) 없음")
        result = {"sku": sku, "stock": [dict(row) for row in rows]}
        if totals:  # 뺄셈과 덧셈은 모델 대신 코드가 함
            for row in result["stock"]:
                row["available"] = row["on_hand"] - row["reserved"]
            result["available_total"] = sum(
                row["available"] for row in result["stock"]
            )
        return result

    return [find_products, get_stock]


async def answer_stock(
    question: str,
    llm: LLM,
    db: Connection,
    limits: Limits = Limits(),
    watch: Watch | None = None,
    totals: bool = True,
) -> RunState:
    state = RunState.start(SYSTEM, question)
    tools = stock_tools(db, totals)
    dispatch = with_notice(make_dispatch(tools))
    return await run_agent(state, llm, tools, dispatch, limits, watch)


def show_step(state: RunState) -> None:
    """방금 더해진 메시지 하나를 보여 준다."""
    last = state.messages[-1]
    if state.status not in ("running", "done"):
        print(f"[멈춤] {state.status}: {state.note}")
    elif last.role == "tool":
        mark = "오류" if last.is_error else "결과"
        print(f"  [{mark}] {last.text[:200]}")
    elif last.calls:
        for call in last.calls:
            print(f"[모델이 요청] {call.name} {call.args}")
    else:
        print(f"[답]\n{last.text}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    llm = ask_llm("recordings/ch01-ask.jsonl", args.question, args.live)
    state = await answer_stock(
        args.question, llm, fresh_db(), watch=show_step
    )
    dollars = cost_usd(state.usage, llm.model)
    print(f"\n모델 호출 {state.model_calls}번, ${dollars:.5f}")


if __name__ == "__main__":
    asyncio.run(main())
