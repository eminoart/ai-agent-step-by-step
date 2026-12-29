"""회사가 전부터 쓰던 것으로 치는 배송 REST API(모의)."""

import asyncio
import json
import os
import secrets
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

DATA = Path(__file__).parent / "data" / "shipments.json"
SLOW = {"MT-7010"}  # 늘 늦게 답하는 운송장


async def get_shipment(request: Request) -> JSONResponse:
    sent = request.headers.get("X-API-Key", "")
    if not secrets.compare_digest(sent, os.environ["SHIPPING_API_KEY"]):
        return JSONResponse({"error": "UNAUTHORIZED"}, status_code=401)
    shipments = json.loads(DATA.read_text(encoding="utf-8"))
    tracking_no = request.path_params["tracking_no"]
    if tracking_no in SLOW:
        await asyncio.sleep(3)
    if tracking_no not in shipments:
        return JSONResponse({"error": "NOT_FOUND"}, status_code=404)
    return JSONResponse(shipments[tracking_no])


app = Starlette(routes=[
    Route("/v1/shipments/{tracking_no}", get_shipment),
])


if __name__ == "__main__":
    if not os.environ.get("SHIPPING_API_KEY"):
        raise SystemExit("SHIPPING_API_KEY를 정해야 시작할 수 있음")
    port = int(os.environ.get("SHIPPING_API_PORT", "8801"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
