"""첫 실험 때의 코드 규칙. 그때 결과를 다시 보려고 그대로 둔다.

지금 쓰는 규칙은 mulpure/expense_rules.py에 있다.

모델이 영수증에서 읽은 승인번호와 결제 금액을 믿고 계산한다.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from sqlite3 import Connection

LIMITS = {"식대": 15_000, "회식": 50_000, "숙박": 120_000}
# 글의 뜻을 읽어야 해서 모델의 판정을 그대로 쓰는 것
BY_READING = ("출장 밖", "제외 품목")


def limit_for(row: dict) -> float:
    """식대와 회식은 참석자 수, 숙박은 박수를 곱한다."""
    if row["category"] not in LIMITS:
        return float("inf")
    if row["category"] == "숙박":
        count = int(re.search(r"(\d+)박", row["memo"])[1])
    else:
        count = len(re.findall(r"E\d+", row["memo"]))
    return LIMITS[row["category"]] * count


def code_verdicts(rows: Sequence[dict]) -> dict[str, str]:
    receipts, visits = defaultdict(list), defaultdict(list)
    for row in rows:
        receipts[row["approval_no"]].append(row)
        visit = row["employee_id"], row["charged_on"], row["shop"]
        visits[visit].append(row)
    verdicts = {}
    for row in rows:
        visit = row["employee_id"], row["charged_on"], row["shop"]
        together = sum(other["paid"] for other in visits[visit])
        if len(receipts[row["approval_no"]]) > 1:
            verdict = "중복 청구"
        elif row["paid"] != row["amount"]:
            verdict = "금액 불일치"
        elif row["paid"] > limit_for(row):
            verdict = "한도 초과"
        elif together > limit_for(row):
            verdict = "나눠 결제"
        elif row["verdict"] in BY_READING:
            verdict = row["verdict"]
        else:
            verdict = "정상"
        verdicts[row["charge_id"]] = verdict
    return verdicts


def settle(db: Connection, bundle: str) -> None:
    """기록된 판정을 코드의 판정으로 바꾼다."""
    rows = [dict(row) for row in db.execute(
        "SELECT * FROM findings JOIN charges USING (charge_id) "
        "WHERE bundle_id = ?", [bundle]
    )]
    db.executemany(
        "UPDATE findings SET verdict = ? WHERE charge_id = ?",
        [(verdict, one) for one, verdict in code_verdicts(rows).items()],
    )
    db.commit()
