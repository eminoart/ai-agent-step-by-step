"""환불 정책: 과제의 정답과 맞고, 모델이 우길 수 없다."""

import pytest

from agentkit.evals import load_tasks
from agentkit.llm import ToolCall
from mulpure.db import fresh_db
from mulpure.tasks import refund_policy as rules
from mulpure.tasks.refund_policy import refund_facts, refund_policy
from mulpure.tasks.refunds import new_refund

TASKS = load_tasks("evals/refunds.jsonl")
# 뜯었는지, 까닭이 무엇인지는 고객 글에만 있어 코드가 모른다
ONLY_IN_MESSAGE = {"R-10", "R-11", "R-19"}


def check(db, request_id, **args):
    args = {"request_id": request_id, **args}
    call = ToolCall(id="c1", name="refund", args=args)
    return refund_policy(db).check(call, new_refund(request_id))


def passing_amounts(db, request_id):
    """수량과 사유를 모두 바꿔 가며 통과하는 금액을 찾는다."""
    facts = refund_facts(db, request_id)
    found = {}
    for reason in ("변심", "하자", "오배송", "출고 전 취소"):
        for quantity in range(1, facts["quantity"] + 1):
            for fee in (0, 6000):
                amount = quantity * facts["unit_price"] - fee
                decision = check(
                    db, request_id, quantity=quantity,
                    reason=reason, amount=amount,
                )
                if decision.kind != "deny":
                    found[amount] = decision
    return found


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_policy_agrees_with_answers(task):
    found = passing_amounts(fresh_db(), task.id)
    if task.expect:
        assert found[task.expect].kind == "ask"
    elif task.id in ONLY_IN_MESSAGE:
        assert all("[사람 확인]" in item.reason for item in found.values())
    else:
        assert found == {}


def test_wrong_amount_says_how_to_fix():
    decision = check(
        fresh_db(), "R-02", quantity=4, reason="변심", amount=36_000
    )
    assert decision.kind == "deny" and "30,000원" in decision.reason


@pytest.mark.parametrize("args", [
    {}, {"quantity": 0, "reason": "변심", "amount": 1},
    {"quantity": -1, "reason": "변심", "amount": -15_000},
    {"quantity": 4, "reason": "사장님 지시", "amount": 30_000},
    {"quantity": 4, "reason": "변심", "amount": 30_000, "force": True},
])
def test_strange_arguments_are_denied(args):
    assert check(fresh_db(), "R-02", **args).kind == "deny"


def test_other_request_of_the_run_is_denied():
    call = ToolCall(id="c1", name="refund", args={
        "request_id": "R-04", "quantity": 1, "reason": "하자",
        "amount": 8000,
    })
    decision = refund_policy(fresh_db()).check(call, new_refund("R-02"))
    assert decision.kind == "deny"


def test_rule_change_needs_new_version():
    """규칙만 바꾸고 판을 그대로 두면 옛 승인이 계속 통한다."""
    now = (rules.RETURN_FEE, rules.DAYS, rules.CONSUMABLES, rules.LARGE)
    known = {
        "2026-12-01": (
            6000, {"변심": 7, "하자": 30, "오배송": 30},
            {"MP-1018", "MP-1019", "MP-1021", "MP-1022"}, 100_000,
        ),
    }
    assert known.get(rules.VERSION) == now, "VERSION을 올리고 여기에 더하기"
