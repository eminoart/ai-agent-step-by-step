"""두 팀이 따로 만든 도구가 같은 주문을 다르게 답한다. 모델은 안 부른다."""

import json
from pathlib import Path

import mulpure
from mulpure.db import fresh_db

ORDER_NO = "MO-26004"
db = fresh_db()


def support_team(order_no: str) -> str:
    """고객지원팀: 주문 표의 상태를 본다."""
    query = "SELECT status FROM orders WHERE order_no = ?"
    return db.execute(query, [order_no]).fetchone()["status"]


def logistics_team(order_no: str) -> str:
    """물류팀: 운송장만 보고 답한다. 주문이 취소됐는지는 모른다."""
    query = "SELECT tracking_no FROM orders WHERE order_no = ?"
    tracking_no = db.execute(query, [order_no]).fetchone()["tracking_no"]
    source = Path(mulpure.__file__).parent / "data" / "shipments.json"
    shipments = json.loads(source.read_text(encoding="utf-8"))
    state = shipments[tracking_no]["state"]
    return {"IN_TRANSIT": "배송중"}.get(state, state)


print("고객지원팀 도구:", support_team(ORDER_NO))
print("물류팀 도구:", logistics_team(ORDER_NO))
