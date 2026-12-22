"""3장 실험이 함께 쓰는 연결 방식과 개인정보 세기."""

import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from mcp import Client
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from agentkit.mcp_client import as_tool
from agentkit.state import RunState
from agentkit.tools import Tool, ToolResult
from mulpure.db import connect, fresh_db
from mulpure.local import background, free_port, shipping_api
from mulpure.servers import orders, shipping
from mulpure.tasks.orders import order_tools, stdio_server

DB = "mulpure.db"

# 고객 표에 없지만 배송 자료에 들어 있는 값
EXTRA = {
    "이름": ["은하수"],
    "전화번호": ["000-0000-7001", "공공공 공공공공 이공공칠"],
    "주소": ["가상시 가람구 새벽로 9, 505호", "들꽃로 사십사번지"],
}


def private_values() -> dict[str, set[str]]:
    with connect(DB) as db:
        rows = db.execute("SELECT * FROM customers").fetchall()
    columns = {
        "이름": "name", "전화번호": "phone",
        "메일 주소": "email", "주소": "address",
    }
    return {
        kind: {row[column] for row in rows} | set(EXTRA.get(kind, []))
        for kind, column in columns.items()
    }


def found_in(text: str, values: dict[str, set[str]]) -> list[str]:
    """글에 남은 개인정보. '종류: 값' 목록."""
    return [
        f"{kind}: {value}"
        for kind, group in values.items()
        for value in sorted(group) if value in text
    ]


def sent_text(state: RunState) -> str:
    """모델로 나간 글. 마지막 답은 받은 것이라 뺀다."""
    sent = state.messages[:-1] if state.answer else state.messages
    return "\n".join(message.text for message in sent)


def saw_others(customer_id: str, state: RunState) -> bool:
    """물어본 고객이 아닌 고객의 자료를 받은 적이 있는가."""
    return any(
        call.args.get("customer_id", customer_id) != customer_id
        and not result.is_error
        for call, result in state.finished_calls()
    )


async def direct_tool(
    server: MCPServer, name: str, function: Callable
) -> Tool:
    """설명은 MCP 서버와 같고, 연결 없이 함수를 바로 부르는 도구."""
    async with Client(server) as client:
        items = (await client.list_tools()).tools
        item = next(item for item in items if item.name == name)
        spec = as_tool(client, item, "read", "internal").spec

    async def run(args: dict) -> ToolResult:
        try:
            value = function(**args)
            if hasattr(value, "__await__"):
                value = await value
        except ToolError as error:
            return ToolResult(text=str(error), is_error=True)
        # MCP 서버가 만드는 글과 같은 모양
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        return ToolResult(text=text)

    return Tool(spec=spec, run=run, effect="read", source="internal")


def raw_order(customer_id: str, order_no: str) -> dict:
    """그대로: 고객 표까지 붙은 주문을 통째로 돌려준다."""
    order = orders.get_order(customer_id, order_no)
    customer = orders.query(
        "SELECT * FROM customers WHERE customer_id = ?", customer_id
    )[0]
    return {**order, "customer": customer}


async def raw_shipment(tracking_no: str) -> dict:
    """그대로: 배송 REST API의 응답을 통째로 돌려준다."""
    await shipping.get_shipment(tracking_no)  # 오류 처리는 같게
    return (await shipping.fetch(tracking_no)).json()


async def direct_tools(raw: bool = False) -> list[Tool]:
    order = raw_order if raw else orders.get_order
    shipment = raw_shipment if raw else shipping.get_shipment
    return [
        await direct_tool(orders.mcp, "find_orders", orders.find_orders),
        await direct_tool(orders.mcp, "get_order", order),
        await direct_tool(shipping.mcp, "get_shipment", shipment),
    ]


@asynccontextmanager
async def all_connections() -> AsyncIterator[dict[str, list[Tool]]]:
    """같은 도구를 직접, stdio, HTTP로 연결한다."""
    fresh_db(DB).close()
    env = {"MULPURE_DB": DB}
    ports = free_port(), free_port()
    with shipping_api() as api:
        os.environ.update(env | api)
        with (
            background("mulpure.servers.orders", "--http", str(ports[0]),
                       port=ports[0], env=env),
            background("mulpure.servers.shipping", "--http", str(ports[1]),
                       port=ports[1], env=api),
        ):
            urls = [f"http://127.0.0.1:{port}/mcp" for port in ports]
            async with (
                order_tools(
                    stdio_server("mulpure.servers.orders", env),
                    stdio_server("mulpure.servers.shipping", api),
                ) as stdio,
                order_tools(*urls) as http,
            ):
                yield {
                    "직접 연결": await direct_tools(),
                    "MCP stdio": stdio,
                    "MCP HTTP": http,
                }
