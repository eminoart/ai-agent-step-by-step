"""배송 MCP 서버. 이미 있는 배송 REST API를 얇게 감싼다."""

import os
from typing import Annotated

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from mulpure.servers.run import run_server

mcp = MCPServer("mulpure-shipping", log_level="WARNING")
STATES = {
    "IN_TRANSIT": "배송중",
    "DELAYED": "배송 지연",
    "DELIVERED": "배송완료",
    "RETURNED": "반품 회수 끝",
}


async def fetch(tracking_no: str) -> httpx2.Response:
    base = os.environ.get("SHIPPING_API_URL", "http://127.0.0.1:8801")
    # 키는 서버만 앎. 도구 인자와 결과에는 넣지 않음
    headers = {"X-API-Key": os.environ["SHIPPING_API_KEY"]}
    async with httpx2.AsyncClient(headers=headers, timeout=1.0) as http:
        return await http.get(f"{base}/v1/shipments/{tracking_no}")


@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
async def get_shipment(
    tracking_no: Annotated[
        str,
        Field(description="운송장 번호", pattern=r"^MT-\d{4}$"),
    ],
) -> dict:
    """운송장 번호로 배송 상태, 도착 예정일, 배송 메모를 본다."""
    try:
        response = await fetch(tracking_no)
    except httpx2.TimeoutException:
        raise ToolError(
            "배송 시스템이 제때 답하지 않음. 배송 상태를 확인할 수 없음"
        )
    if response.status_code == 404:
        raise ToolError(f"{tracking_no}은(는) 아직 등록되지 않은 운송장")
    response.raise_for_status()
    data = response.json()
    return {
        "status": STATES.get(data["state"], data["state"]),
        "expected_on": data["eta"],
        "location": data["location"],
        "memo": data["memo"],
    }


if __name__ == "__main__":
    run_server(mcp)
