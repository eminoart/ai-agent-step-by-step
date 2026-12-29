"""환불 정책을 코드로 검사한다. 근거는 모델의 말이 아니라 사내 기록."""

import json
from datetime import date
from sqlite3 import Connection
from typing import Literal

from pydantic import BaseModel, ConfigDict

from agentkit.llm import ToolCall
from agentkit.policy import Decision, Policy
from agentkit.state import RunState

VERSION = "2026-12-01"
RETURN_FEE = 6000  # 단순 변심일 때 고객이 내는 왕복 배송비
DAYS = {"변심": 7, "하자": 30, "오배송": 30}
CONSUMABLES = {"MP-1018", "MP-1019", "MP-1021", "MP-1022"}
LARGE = 100_000

Reason = Literal["변심", "하자", "오배송", "출고 전 취소"]


class RefundArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str
    quantity: int
    reason: Reason
    amount: int


def refund_facts(db: Connection, request_id: str) -> dict | None:
    """신청, 주문, 앞선 환불을 한 줄로 모은다."""
    row = db.execute(
        """SELECT r.*, p.customer_id AS buyer, p.sku, p.quantity,
            p.unit_price, p.status, p.delivered_on,
            (SELECT coalesce(sum(quantity), 0) FROM refunds
             WHERE order_no = r.order_no) AS refunded,
            (SELECT amount FROM refunds
             WHERE request_id = r.request_id) AS paid_back
        FROM refund_requests r JOIN purchases p USING (order_no)
        WHERE request_id = ?""",
        [request_id],
    ).fetchone()
    return dict(row) if row else None


def refund_problem(facts: dict, args: RefundArgs) -> str:
    """정책에 어긋나는 첫 까닭. 없으면 빈 글."""
    if facts["paid_back"]:
        return f"이미 {facts['paid_back']:,}원을 환불한 신청"
    if facts["customer_id"] != facts["buyer"]:
        return "신청한 고객의 주문이 아님"
    left = facts["quantity"] - facts["refunded"]
    if not 0 < args.quantity <= left:
        return f"환불할 수 있는 수량은 {left}개"
    if args.reason == "출고 전 취소":
        if facts["status"] != "상품준비중":
            return f"출고 전이 아님. 주문 상태는 {facts['status']}"
    else:
        problem = delivery_problem(facts, args.reason)
        if problem:
            return problem
    fee = RETURN_FEE if args.reason == "변심" else 0
    right = args.quantity * facts["unit_price"] - fee
    if right <= 0:
        return "배송비를 빼면 환불할 금액이 없음"
    if args.amount != right:
        return (
            f"금액이 다름. {args.quantity}개 x {facts['unit_price']:,}원"
            f" - 배송비 {fee:,}원 = {right:,}원"
        )
    return ""


def delivery_problem(facts: dict, reason: Reason) -> str:
    if facts["status"] != "배송완료":
        return f"배송완료된 주문이 아님. 주문 상태는 {facts['status']}"
    asked = date.fromisoformat(facts["requested_on"])
    days = (asked - date.fromisoformat(facts["delivered_on"])).days
    if days > DAYS[reason]:
        return f"{reason} 신청 기한 {DAYS[reason]}일이 지남({days}일째 신청)"
    if reason != "변심" and facts["inspection"] != "확인됨":
        return f"물류팀 확인 결과가 '{facts['inspection']}'"
    return ""


def refund_policy(db: Connection) -> Policy:
    def check(call: ToolCall, state: RunState) -> Decision:
        args = RefundArgs.model_validate(call.args)
        if args.request_id != state.meta["request_id"]:
            return Decision("deny", "지금 처리하는 신청이 아님")
        facts = refund_facts(db, args.request_id)
        if facts is None:
            return Decision("deny", f"없는 신청: {args.request_id}")
        problem = refund_problem(facts, args)
        if problem:
            return Decision("deny", problem)
        # 돈이 나가는 일이라 정책에 맞아도 사람이 승인
        return Decision("ask", what_to_check(facts, args))

    return Policy(version=VERSION, rules={"refund": check})


def what_to_check(facts: dict, args: RefundArgs) -> str:
    """코드가 확인한 것과 사람이 봐야 할 것을 갈라 적는다."""
    message = json.dumps(facts["message"], ensure_ascii=False)
    notes = [
        f"{facts['order_no']} 기록과 기한·금액이 맞음"
        f" ({facts['status']}, 산 수량 {facts['quantity']}개,"
        f" 앞서 환불 {facts['refunded']}개)",
        f"[사람 확인] {args.reason}, {args.quantity}개가 고객 글과 맞는지: "
        + message,
    ]
    if facts["sku"] in CONSUMABLES and args.reason == "변심":
        notes.append("[사람 확인] 욕실 소모품을 뜯었는지")
    if args.amount > LARGE:
        notes.append("[사람 확인] 10만 원 넘음")
    return "\n  ".join(notes)
