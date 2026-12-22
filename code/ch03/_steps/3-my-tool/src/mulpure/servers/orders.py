"""주문 MCP 서버. 주문 데이터베이스를 읽기만 한다."""

import os
from contextlib import closing
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from mulpure.db import connect
from mulpure.servers.run import run_server

mcp = MCPServer("mulpure-orders", log_level="WARNING")
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

CustomerId = Annotated[str, Field(description="고객 번호. 예: C101")]
OrderNo = Annotated[str, Field(description="주문 번호. 예: MO-26001")]


def query(sql: str, *values: str) -> list[dict]:
    path = os.environ.get("MULPURE_DB", "mulpure.db")
    with closing(connect(path)) as db:
        return [dict(row) for row in db.execute(sql, values)]


@mcp.tool(annotations=READ_ONLY)
def find_orders(customer_id: CustomerId) -> dict:
    """고객의 주문을 최근 것부터 보여 준다."""
    rows = query(
        """SELECT order_no, ordered_on, status FROM orders
        WHERE customer_id = ? ORDER BY ordered_on DESC""",
        customer_id,
    )
    return {"orders": rows}


@mcp.tool(annotations=READ_ONLY)
def get_order(customer_id: CustomerId, order_no: OrderNo) -> dict:
    """주문 하나의 상태, 운송장 번호, 상품과 결제 금액을 본다."""
    # 받는 사람 이름, 전화번호, 주소는 고르지 않음
    orders = query(
        """SELECT order_no, ordered_on, status, tracking_no FROM orders
        WHERE order_no = ? AND customer_id = ?""",
        order_no, customer_id,
    )
    if not orders:
        raise ToolError(f"{customer_id}의 주문 가운데 {order_no}이(가) 없음")
    items = query(
        """SELECT name, option_name, quantity, unit_price
        FROM order_items JOIN products USING (sku) WHERE order_no = ?""",
        order_no,
    )
    total = sum(item["quantity"] * item["unit_price"] for item in items)
    return {**orders[0], "items": items, "total": total}


@mcp.tool(annotations=READ_ONLY)
def count_pieces(customer_id: CustomerId, order_no: OrderNo) -> dict:
    """주문 하나의 상품을 묶음이 아니라 낱개로 센다."""
    items = query(
        """SELECT name, quantity * pack_size AS pieces
        FROM orders JOIN order_items USING (order_no)
        JOIN products USING (sku)
        WHERE order_no = ? AND customer_id = ?""",
        order_no, customer_id,
    )
    if not items:
        raise ToolError(f"{customer_id}의 주문 가운데 {order_no}이(가) 없음")
    return {"items": items}


if __name__ == "__main__":
    run_server(mcp)
