"""코드 판정은 읽은 값이 맞으면 규정의 문제를 모두 맞힌다."""

import re

import pytest

from agentkit.evals import load_tasks
from mulpure.db import fresh_db
from mulpure.expense_rules import BY_READING, code_verdicts, settle
from mulpure.tasks.expenses import read_findings

TASKS = load_tasks("evals/expenses.jsonl")
TASKS += load_tasks("evals/expenses-confirm.jsonl")


def fill(db, task) -> None:
    """영수증을 바르게 읽고 읽기 판정도 맞힌 에이전트를 흉내 낸다."""
    rows = db.execute(
        "SELECT * FROM charges JOIN receipts USING (charge_id) "
        "WHERE bundle_id = ?", [task.id]).fetchall()
    for row in rows:
        code = re.search(r"(?:승인번호 |승인 |No\.)([\d-]+)", row["body"])
        paid = re.search(
            r"(?:합계|결제 금액:|받은 금액) ([\d,]+)", row["body"])
        right = task.expect.get(row["charge_id"], "정상")
        db.execute(
            "INSERT INTO findings VALUES (?, ?, ?, '', ?, NULL)",
            [row["charge_id"], code[1].replace("-", ""),
             int(paid[1].replace(",", "")),
             right if right in BY_READING else "정상"])


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_code_settles_what_is_arithmetic(task):
    db = fresh_db()
    fill(db, task)
    settle(db, task.id)
    found = {row["charge_id"]: row["verdict"]
             for row in read_findings(db, task.id)
             if row["verdict"] != "정상"}
    assert found == task.expect


def charge(number: int, **changes) -> dict:
    """문제없는 식대 한 건에서 필요한 칸만 바꾼다."""
    paid = changes.get("paid", 9000)
    return {
        "charge_id": str(number), "employee_id": "E101",
        "charged_on": "2026-11-10", "shop": "솔잎식당", "category": "식대",
        "memo": "참석 E101", "amount": paid, "paid": paid,
        "approval_no": str(number), "on_trip": 0, "verdict": "정상",
        **changes,
    }


@pytest.mark.parametrize("changes, right", [
    # 출장은 숙박과 교통에서만 따진다
    ({"verdict": "출장 밖"}, "정상"),
    ({"verdict": "출장 밖", "category": "비품"}, "정상"),
    ({"verdict": "출장 밖", "category": "교통"}, "출장 밖"),
    # 숙박은 기간 밖이면 모델이 정상이라 해도 문제. 지역은 모델의 몫
    ({"category": "숙박", "memo": "출장 숙박 1박"}, "출장 밖"),
    ({"category": "숙박", "memo": "출장 숙박 1박", "on_trip": 1}, "정상"),
    # 밤 택시일 수 있으니 기간 밖 교통을 코드가 정하지 않는다
    ({"category": "교통"}, "정상"),
    # 셈으로 끝나는 네 가지는 모델의 판정을 쓰지 않는다
    ({"verdict": "한도 초과"}, "정상"),
    ({"paid": 15_000}, "정상"),
    ({"paid": 15_001}, "한도 초과"),
    ({"amount": 8000}, "금액 불일치"),
])
def test_one_charge(changes, right):
    assert code_verdicts([charge(1, **changes)]) == {"1": right}


def test_approval_numbers_match_with_or_without_a_dash():
    rows = [charge(1, approval_no="1234-5678"),
            charge(2, approval_no="12345678", employee_id="E102")]
    assert set(code_verdicts(rows).values()) == {"중복 청구"}


@pytest.mark.parametrize("first, second, right", [
    (9000, 9000, ["나눠 결제", "나눠 결제"]),
    (7000, 8000, ["정상", "정상"]),
    # 규정은 "하나씩은 한도 안이지만"이라고 한다
    (16_000, 9000, ["한도 초과", "정상"]),
])
def test_two_payments_in_one_visit(first, second, right):
    rows = [charge(1, paid=first), charge(2, paid=second)]
    assert list(code_verdicts(rows).values()) == right


def test_unread_approval_numbers_are_not_duplicates():
    rows = [charge(number, approval_no=text, employee_id=f"E10{number}")
            for number, text in enumerate(["", "없음", ""], 1)]
    assert set(code_verdicts(rows).values()) == {"정상"}
