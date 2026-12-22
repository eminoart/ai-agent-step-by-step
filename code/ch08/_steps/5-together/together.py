"""정책 검사, 승인, 신원, 중복 막기를 발주 업무 하나에 함께 붙인다."""

from functools import partial
from sqlite3 import Connection

from window import ASKED_BY, ORDER, READ, SignedSupplier

from agentkit.approval import ApprovalDesk, approval_by, fingerprint
from agentkit.effects import StepLog, resume_started, run_once
from agentkit.identity import with_approver, with_identity
from agentkit.llm import ToolCall
from agentkit.loop import Dispatch, make_dispatch
from agentkit.policy import Policy, with_policy
from agentkit.redact import with_redaction
from agentkit.state import RunState
from agentkit.tools import Tool
from mulpure.tasks.purchase import KEYS, purchase_policy

SCOPES = {"place_order": f"{READ} {ORDER}"}


def may_approve(db: Connection, call: ToolCall, by: str) -> bool:
    """구매팀 직원만 승인한다. 신청한 본인은 승인하지 못한다."""
    row = db.execute(
        "SELECT team FROM employees WHERE employee_id = ?", [by]
    ).fetchone()
    return row is not None and row["team"] == "구매팀" and by != ASKED_BY


def may_resend(
    desk: ApprovalDesk, policy: Policy, call: ToolCall, state: RunState
) -> bool:
    """시작만 적힌 발주를 새로 보내도 되는가. 승인이 아직 살아 있어야 한다."""
    decision = policy.check(call, state)
    ticket = desk.latest(state.meta["run_id"], call.id)
    if decision.kind == "deny" or not ticket:
        return False
    mark = fingerprint(call, policy.version, decision.reason)
    return ticket.status == "used" and not desk.problem(ticket, mark)


def together(
    db: Connection, desk: ApprovalDesk, log: StepLog,
    supplier: SignedSupplier, tools: list[Tool],
) -> Dispatch:
    """안쪽부터 감싼다. 나중에 감싼 것이 먼저 본다."""
    policy, find = purchase_policy(db), supplier.find
    inner = run_once(make_dispatch(tools), log, KEYS, find)
    inner = with_redaction(inner)  # 조회로 찾은 결과도 가림
    inner = with_identity(inner, supplier.identity, SCOPES)
    approval = with_approver(
        desk, approval_by(desk, inner), partial(may_approve, db)
    )
    gate = with_policy(inner, tools, policy, approval)
    still_ok = partial(may_resend, desk, policy)
    return resume_started(inner, log, KEYS, find, gate, still_ok)
