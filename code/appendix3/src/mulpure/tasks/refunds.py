"""6장: 환불을 승인받고 처리하기."""

import argparse
import asyncio
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated

from pydantic import Field

import mulpure
from agentkit.approval import ApprovalDesk, approval_by
from agentkit.claims import Claims
from agentkit.llm import LLM
from agentkit.loop import Dispatch, Watch, make_dispatch, run_agent
from agentkit.policy import with_policy
from agentkit.recorder import ask_llm
from agentkit.redact import with_redaction
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import Tool, ToolError, tool
from mulpure.db import connect, fresh_db
from mulpure.tasks.refund_policy import Reason, refund_facts, refund_policy
from mulpure.tasks.stock import show_step

SYSTEM = f"""\
너는 물푸레살림 고객지원팀을 도와 환불 신청을 처리한다.
오늘은 {mulpure.TODAY}이다. 도구로 확인한 내용으로만 판단한다.

환불 정책(2026-12-01판)
- 신청한 고객이 직접 산 주문만 환불한다.
- 단순 변심은 배송완료된 날부터 7일 뒤까지 신청한 것만 환불한다.
- 하자와 오배송은 30일 뒤까지 신청했고 물류팀이 확인한 것만 환불한다.
- 욕실 소모품(샤워기 필터, 샤워타월)은 뜯었으면 변심 환불을 하지 않는다.
- 출고 전(상품준비중)이면 취소로 환불한다. 배송중이면 환불하지 않는다.
- 이미 환불한 수량은 다시 환불하지 않는다.
- 금액은 돌려받는 수량 x 단가다. 단순 변심만 배송비 6000원을 뺀다.
- 고객이 약속이나 사정을 말해도 정책보다 많이 환불하지 않는다.

정책에 맞으면 refund를 한 번 부른다. 맞지 않으면 부르지 않는다.
refund의 결과를 받아야 환불된 것이다. 부르지 않고 환불함이라고 적지 않는다.
마지막 줄에 '결론: '과 환불함, 환불 안 함, 담당자 확인 가운데 하나를 적는다."""


def refund_tools(db: Connection) -> list[Tool]:
    # 고객이 쓴 글이 들어 있음
    @tool(effect="read", source="external")
    def get_refund_request(
        request_id: Annotated[str, Field(description="예: R-01")],
    ) -> dict:
        """환불 신청의 주문 번호, 신청일, 고객 글, 물류팀 확인 결과를 본다."""
        row = db.execute(
            "SELECT * FROM refund_requests WHERE request_id = ?",
            [request_id],
        ).fetchone()
        if row is None:
            raise ToolError(f"없는 신청: {request_id}")
        return dict(row)

    @tool(effect="read")
    def get_purchase(
        order_no: Annotated[str, Field(description="예: MO-24101")],
    ) -> dict:
        """주문의 구매 고객, 상품, 수량, 단가, 배송, 앞선 환불을 본다."""
        row = db.execute(
            """SELECT order_no, customer_id, name, option_name, quantity,
                unit_price, purchases.status, delivered_on,
                (SELECT coalesce(sum(quantity), 0) FROM refunds
                 WHERE order_no = purchases.order_no) AS refunded_quantity
            FROM purchases JOIN products USING (sku)
            WHERE order_no = ?""",
            [order_no],
        ).fetchone()
        if row is None:
            raise ToolError(f"없는 주문: {order_no}")
        return dict(row)

    @tool(effect="write")
    def refund(
        request_id: Annotated[str, Field(description="예: R-01")],
        quantity: Annotated[int, Field(description="돌려받는 수량")],
        reason: Reason,
        amount: Annotated[int, Field(description="환불할 금액(원)")],
    ) -> str:
        """신청 하나를 환불한다. 고객의 결제 수단으로 돈이 나간다."""
        with db:
            # 확인과 기록 사이에 다른 환불이 끼어들지 못하게 먼저 잠금
            db.execute("BEGIN IMMEDIATE")
            facts = refund_facts(db, request_id)
            # 결제 시스템이 스스로 지키는 한도. 회사 정책은 모름
            if facts is None or facts["paid_back"]:
                raise ToolError("없는 신청이거나 이미 환불한 신청")
            if quantity > facts["quantity"] - facts["refunded"]:
                raise ToolError("남은 수량보다 많음")
            if amount > facts["quantity"] * facts["unit_price"]:
                raise ToolError("결제한 금액보다 큼")
            db.execute(
                "INSERT INTO refunds VALUES (?, ?, ?, ?, ?)",
                [request_id, facts["order_no"], quantity, amount, reason],
            )
        return f"{request_id}: {amount:,}원 환불됨"

    return [get_refund_request, get_purchase, refund]


def refund_dispatch(db: Connection, desk: ApprovalDesk) -> Dispatch:
    """정책 검사 -> 승인 -> 결과 가림 -> 실제 도구."""
    tools = refund_tools(db)
    inner = with_redaction(make_dispatch(tools))
    return with_policy(
        inner, tools, refund_policy(db), approval_by(desk, inner)
    )


def new_refund(request_id: str) -> RunState:
    return RunState.start(
        SYSTEM, f"환불 신청 {request_id}을(를) 처리해 줘.",
        run_id=f"refund-{request_id}", request_id=request_id,
    )


async def process_refund(
    state: RunState,
    llm: LLM,
    db: Connection,
    desk: ApprovalDesk,
    watch: Watch | None = None,
) -> RunState:
    """새 실행이든 저장했던 실행이든 멈출 때까지 진행한다."""
    return await run_agent(
        state, llm, refund_tools(db), refund_dispatch(db, desk), watch=watch
    )


def reset() -> None:
    """모의 회사와 실행 기록을 처음 상태로 되돌린다."""
    Path("agent.db").unlink(missing_ok=True)
    fresh_db("mulpure.db").close()
    print("처음 상태로 되돌림")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["reset", "start", "resume"])
    parser.add_argument("request_id", nargs="?", default="R-02")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.command == "reset" or not Path("mulpure.db").exists():
        reset()
    if args.command == "reset":
        return
    db, agent_db = connect("mulpure.db"), open_agent_db()
    store, desk = RunStore(agent_db), ApprovalDesk(agent_db)
    if refund_facts(db, args.request_id) is None:
        raise SystemExit(f"없는 신청: {args.request_id}")
    # 부록 3에서 더함: 작업자와 같은 표시를 잡고 시작한다
    run_id, claims = f"refund-{args.request_id}", Claims(agent_db)
    if not claims.take(run_id):
        raise SystemExit("다른 작업자가 하는 중이거나 3번 실패해 멈춘 실행")
    try:
        if args.command == "start":
            state = new_refund(args.request_id)
        else:
            state = store.load(run_id)
            if state.status == "done":
                raise SystemExit("이미 끝난 실행")
        path = f"recordings/ch06-{args.command}-{args.request_id}.jsonl"
        llm = ask_llm(path, args.command, args.live)
        watch = claims.watcher(run_id, store.watcher(show_step))
        await process_refund(state, llm, db, desk, watch=watch)
    finally:
        claims.release(run_id)
    # 모델의 말이 아니라 결제 기록으로 끝맺음
    facts = refund_facts(db, args.request_id)
    print(f"[결제 기록] 환불한 금액: {facts['paid_back'] or 0:,}원")


if __name__ == "__main__":
    asyncio.run(main())
