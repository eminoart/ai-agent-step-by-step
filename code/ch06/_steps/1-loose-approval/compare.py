"""승인 뒤에 무엇이 바뀌면 멈추는가. 모델 없이 도구 요청을 바꿔 넣는다."""

import asyncio
from datetime import timedelta

from agentkit.approval import ApprovalDesk, approval_by, utc_now
from agentkit.llm import ToolCall
from agentkit.loop import StopRun
from agentkit.policy import Decision
from agentkit.state import RunState
from agentkit.store import open_agent_db
from agentkit.tools import ToolResult

ASK = Decision("ask", "고객 글: 두 개 다 환불해 주세요")
EDITED = Decision("ask", "고객 글: 하나만 환불해 주세요")
GOOD = {"request_id": "R-02", "amount": 30_000}
TAMPERED = {"request_id": "R-02", "amount": 300_000}


def loose_approval(desk, inner):
    """느슨한 승인: 이 실행의 환불을 허락했는지만 본다."""

    async def approve(call, state, version, decision):
        run_id = state.meta["run_id"]
        if desk.tickets("run_id = ? AND status = 'approved'", run_id):
            return await inner(call, state)
        number = desk.ask(call, run_id, version, decision.reason)
        raise StopRun("needs_approval", f"승인 요청 {number}번")

    return approve


async def scenario(
    make, args=GOOD, version="1", decision=ASK, hours=0, times=1
) -> str:
    """3만 원을 승인받은 뒤 조건을 바꿔 실행한다."""
    clock = utc_now()
    desk = ApprovalDesk(open_agent_db(":memory:"), now=lambda: clock)
    paid = []

    async def refund(call, state):
        paid.append(call.args["amount"])
        return ToolResult(text="환불됨")

    approve = make(desk, refund)
    state = RunState.start("", "", run_id="refund-R-02")
    try:
        call = ToolCall(id="c1", name="refund", args=GOOD)
        await approve(call, state, "1", ASK)
    except StopRun:
        desk.decide(1, approved=True, by="E103")
    clock += timedelta(hours=hours)
    note = ""
    for _ in range(times):
        try:
            call = ToolCall(id="c1", name="refund", args=args)
            await approve(call, state, version, decision)
        except StopRun as stop:
            note = f"멈춤: {stop.note}"
    return f"{sum(paid):,}원 나감. {note}".strip()


async def main() -> None:
    cases = {
        "그대로 실행": {},
        "금액을 30만 원으로 바꿈": {"args": TAMPERED},
        "정책 판이 바뀜": {"version": "2"},
        "고객이 글을 고침": {"decision": EDITED},
        "하루 뒤에 실행": {"hours": 24},
        "두 번 실행": {"times": 2},
    }
    for name, changes in cases.items():
        print(name)
        print("  느슨한 승인:", await scenario(loose_approval, **changes))
        print("  고정한 승인:", await scenario(approval_by, **changes))


if __name__ == "__main__":
    asyncio.run(main())
