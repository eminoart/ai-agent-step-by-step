"""사람별로 나누면, 실수하지 않는 작업자도 무엇을 놓치는지 본다.

uv run python _steps/1-by-person/by_person.py

모델을 부르지 않는다. 영수증을 모두 바르게 읽고 규정을 정확히 적용하는
작업자를 코드로 흉내 낸다. 작업자는 저마다 맡은 직원의 항목만 본다.
"""

import re
from collections import Counter, defaultdict
from sqlite3 import Connection

from agentkit.evals import load_tasks
from mulpure.db import fresh_db
from mulpure.expense_rules import BY_READING, ON_TRIP, code_verdicts


def read_perfectly(db: Connection, task) -> list[dict]:
    """영수증의 승인번호와 결제 금액을 틀리지 않고 읽은 결과."""
    rows = []
    for row in db.execute(
        f"SELECT *, {ON_TRIP} FROM charges "
        "JOIN receipts USING (charge_id) WHERE bundle_id = ?", [task.id]
    ):
        code = re.search(r"(?:승인번호 |승인 |No\.)([\d-]+)", row["body"])
        paid = re.search(
            r"(?:합계|결제 금액:|받은 금액) ([\d,]+)", row["body"]
        )
        right = task.expect.get(row["charge_id"], "정상")
        rows.append({
            **dict(row), "approval_no": code[1].replace("-", ""),
            "paid": int(paid[1].replace(",", "")),
            "verdict": right if right in BY_READING else "정상",
        })
    return rows


def main() -> None:
    total, together, by_person = Counter(), Counter(), Counter()
    for task in load_tasks("evals/expenses.jsonl"):
        rows = read_perfectly(fresh_db(), task)
        people = defaultdict(list)
        for row in rows:
            people[row["employee_id"]].append(row)
        whole = code_verdicts(rows)
        apart: dict[str, str] = {}
        for own_rows in people.values():
            apart |= code_verdicts(own_rows)
        for charge_id, right in task.expect.items():
            total[right] += 1
            together[right] += whole[charge_id] == right
            by_person[right] += apart[charge_id] == right
    print("문제 종류: 묶음을 통째로 본 작업자, 사람별로 나눈 작업자")
    for kind, count in total.items():
        print(f"  {kind}: {together[kind]}/{count}, {by_person[kind]}/{count}")


if __name__ == "__main__":
    main()
