"""경비 규정 가운데 셈과 비교로 끝나는 것. 모델이 필요 없다.

모델이 영수증에서 읽은 승인번호와 결제 금액을 믿고 계산한다.
글의 뜻을 읽은 판정도 규정이 말하는 분류인지는 코드가 확인한다.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from sqlite3 import Connection

LIMITS = {"식대": 15_000, "회식": 50_000, "숙박": 120_000}
# 글의 뜻을 읽어야 해서 모델의 판정을 그대로 쓰는 것
BY_READING = ("출장 밖", "제외 품목")
TRIP_ONLY = ("숙박", "교통")  # 출장의 기간과 지역을 따지는 분류
ON_TRIP = """EXISTS (
    SELECT 1 FROM trips WHERE trips.bundle_id = charges.bundle_id
    AND trips.employee_id = charges.employee_id
    AND charged_on BETWEEN start_on AND end_on
) AS on_trip"""


def limit_for(row: dict) -> float:
    """식대와 회식은 참석자 수, 숙박은 박수를 곱한다."""
    if row["category"] not in LIMITS:
        return float("inf")
    if row["category"] == "숙박":
        count = int(re.search(r"(\d+)박", row["memo"])[1])
    else:
        count = len(re.findall(r"E\d+", row["memo"]))
    return LIMITS[row["category"]] * count


def approval(row: dict) -> str:
    """승인번호는 숫자만 견준다. 1234-5678과 12345678은 같다.

    읽지 못해 숫자가 없으면 빈 글이다. 빈 글끼리는 견주지 않는다.
    """
    return re.sub(r"\D", "", row["approval_no"])


def by_reading(row: dict) -> str:
    """모델의 읽기 판정 가운데 규정에 맞는 것만 남긴다."""
    if row["category"] == "숙박" and not row["on_trip"]:
        return "출장 밖"  # 날짜만 봐도 안다. 지역은 영수증을 읽어야 함
    if row["verdict"] == "출장 밖" and row["category"] not in TRIP_ONLY:
        return "정상"
    return row["verdict"] if row["verdict"] in BY_READING else "정상"


def code_verdicts(rows: Sequence[dict]) -> dict[str, str]:
    receipts, visits = defaultdict(list), defaultdict(list)
    for row in rows:
        receipts[approval(row)].append(row)
        visit = row["employee_id"], row["charged_on"], row["shop"]
        visits[visit].append(row)
    verdicts = {}
    for row in rows:
        visit = row["employee_id"], row["charged_on"], row["shop"]
        same_visit = visits[visit]
        together = sum(other["paid"] for other in same_visit)
        each_fits = all(o["paid"] <= limit_for(o) for o in same_visit)
        if approval(row) and len(receipts[approval(row)]) > 1:
            verdict = "중복 청구"
        elif row["paid"] != row["amount"]:
            verdict = "금액 불일치"
        elif row["paid"] > limit_for(row):
            verdict = "한도 초과"
        elif each_fits and together > limit_for(row):
            verdict = "나눠 결제"
        else:
            verdict = by_reading(row)
        verdicts[row["charge_id"]] = verdict
    return verdicts


def settle(db: Connection, bundle: str) -> None:
    """기록된 판정을 코드의 판정으로 바꾼다. 확정한 것은 그대로 둔다."""
    rows = [dict(row) for row in db.execute(
        f"SELECT *, {ON_TRIP} FROM findings "
        "JOIN charges USING (charge_id) WHERE bundle_id = ?", [bundle]
    )]
    db.executemany(
        "UPDATE findings SET verdict = ? "
        "WHERE charge_id = ? AND confirmed_by IS NULL",
        [(verdict, one) for one, verdict in code_verdicts(rows).items()],
    )
    db.commit()


def weekend_meals(rows: Sequence[dict]) -> list[str]:
    """출장이 아닌 주말의 식대와 회식. 재무 담당자가 한 번 더 본다."""
    found = []
    for row in rows:
        day = date.fromisoformat(row["charged_on"])
        if day.weekday() < 5:  # 월요일이 0, 금요일이 4
            continue
        if row["category"] in ("식대", "회식") and not row["on_trip"]:
            found.append(row["charge_id"])
    return found
