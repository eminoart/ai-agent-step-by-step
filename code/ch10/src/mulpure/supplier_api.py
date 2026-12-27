"""협력사 발주 창구(모의). 고장을 정해 둔 대로 낸다.

멱등성 키를 받으면 IETF 초안이 권하는 대로 답한다.
같은 키와 같은 내용이면 첫 결과를, 다른 내용이면 422를 준다.
"""

import asyncio
import json
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

TABLE = """
CREATE TABLE IF NOT EXISTS supplier_orders (
    order_no INTEGER PRIMARY KEY,
    idempotency_key TEXT UNIQUE,
    body TEXT NOT NULL,
    status TEXT NOT NULL
)"""


class SupplierDesk:
    """고장은 상품마다, 요청이 올 때마다 하나씩 꺼내 쓴다.

    before: 처리하지 않고 답도 늦음    after: 처리하고 답이 늦음
    refuse: 품절이라 거절              confirm: 받자마자 확정(취소 불가)
    """

    def __init__(
        self, path: str | Path = ":memory:",
        faults: Mapping[str, Sequence[str]] | None = None,
        late: float = 0.6,
    ):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute(TABLE)
        self.faults = {sku: list(f) for sku, f in (faults or {}).items()}
        self.late = late  # 답이 늦을 때 걸리는 초
        self.app = Starlette(routes=[
            Route("/orders", self.create, methods=["POST"]),
            Route("/orders", self.find),
            Route("/orders/{order_no:int}/cancel", self.cancel,
                  methods=["POST"]),
        ])

    def orders(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM supplier_orders")
        return [{**dict(row), **json.loads(row["body"])} for row in rows]

    async def create(self, request: Request) -> JSONResponse:
        body = await request.json()
        plan = self.faults.get(body["sku"], [])
        fault = plan.pop(0) if plan else ""
        if fault == "refuse":
            return JSONResponse({"error": "품절"}, status_code=400)
        if fault == "before":
            await asyncio.sleep(self.late)
            return JSONResponse({"error": "바쁨"}, status_code=503)
        key = request.headers.get("Idempotency-Key")
        answer = self.receive(key, json.dumps(body, sort_keys=True), fault)
        if fault == "after":
            await asyncio.sleep(self.late)
        return answer

    def receive(self, key: str | None, body: str, fault: str) -> JSONResponse:
        first = self.by_key(key) if key else None
        if first and first["body"] != body:
            return JSONResponse({"error": "키가 겹침"}, status_code=422)
        if first is None:
            status = "확정" if fault == "confirm" else "접수"
            with self.db:  # 키와 발주를 한 번에 적음
                self.db.execute(
                    """INSERT INTO supplier_orders
                    (idempotency_key, body, status) VALUES (?, ?, ?)""",
                    [key, body, status],
                )
            first = self.db.execute(
                "SELECT * FROM supplier_orders ORDER BY order_no DESC"
            ).fetchone()
        return self.shown(first)

    def by_key(self, key: str) -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM supplier_orders WHERE idempotency_key = ?", [key]
        ).fetchone()

    def shown(self, row: sqlite3.Row) -> JSONResponse:
        return JSONResponse(
            {"order_no": row["order_no"], "status": row["status"]}
        )

    async def find(self, request: Request) -> JSONResponse:
        row = self.by_key(request.query_params.get("key", ""))
        if row is None:
            return JSONResponse({"error": "없음"}, status_code=404)
        return self.shown(row)

    async def cancel(self, request: Request) -> JSONResponse:
        """접수만 된 발주를 취소한다. 여러 번 불러도 결과가 같다."""
        order_no = request.path_params["order_no"]
        with self.db:
            self.db.execute(
                """UPDATE supplier_orders SET status = '취소'
                WHERE order_no = ? AND status = '접수'""",
                [order_no],
            )
        row = self.db.execute(
            "SELECT * FROM supplier_orders WHERE order_no = ?", [order_no]
        ).fetchone()
        if row["status"] != "취소":
            return JSONResponse({"error": "이미 확정"}, status_code=409)
        return self.shown(row)
