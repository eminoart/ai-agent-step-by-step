"""토큰을 보는 협력사 발주 창구(모의). 완성된 코드로 준다.

supplier_api.py의 창구 앞에 7장의 인증 서버와 토큰 확인을 붙였다.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from starlette.requests import Request
from starlette.responses import JSONResponse

from agentkit.effects import NoAnswer
from agentkit.identity import AuthClient, Identity
from mulpure.access_office import bound_socket, serve
from mulpure.auth_server import AuthServer
from mulpure.servers.token_check import TokenCheck
from mulpure.supplier_api import SupplierDesk
from mulpure.tasks.purchase import Supplier

AGENT = "purchase-agent"
READ, ORDER = "orders:read", "orders:write"
ASKED_BY = "E105"  # 물류팀 직원. 실무에서는 묶음을 신청한 사람을 읽음


class SignedSupplier(Supplier):
    """요청마다 신청자를 대신하는 토큰을 붙인다."""

    def __init__(self, url: str, identity: Identity):
        super().__init__(url)
        self.identity = identity

    async def call(self, method, path, known, **options):
        try:
            token = await self.identity()
        except httpx2.HTTPError:
            raise NoAnswer()  # 토큰을 받지 못해 보내지 않음
        headers = {
            **options.pop("headers", {}), "Authorization": f"Bearer {token}"
        }
        return await super().call(
            method, path, known, headers=headers, **options
        )


class Window:
    """토큰의 대상, 대신하는 쪽, 범위, 묶음을 보고 안쪽 창구로 넘긴다."""

    def __init__(self, desk: SupplierDesk, check: TokenCheck):
        self.desk, self.check = desk, check
        self.seen: list[str] = []  # 받아들인 발주 요청의 신원

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return await self.desk.app(scope, receive, send)
        request = Request(scope)
        header = request.headers.get("Authorization", "")
        token = await self.check.verify_token(header.removeprefix("Bearer "))
        if token is None:
            answer = JSONResponse({"error": "토큰"}, status_code=401)
            return await answer(scope, receive, send)
        actor = token.claims.get("act", {}).get("sub")
        write = request.method == "POST"
        key = (  # 안쪽 창구가 쓰는 것과 같은 자리의 키만 봄
            request.headers.get("Idempotency-Key", "") if write
            else request.query_params.get("key", "")
        )
        if (
            request.url.path != "/orders"  # 취소는 받지 않음
            or actor != AGENT
            or (ORDER if write else READ) not in token.scopes
            or key.split("/")[0] != token.claims.get("request_id")
        ):
            answer = JSONResponse({"error": "범위"}, status_code=403)
            return await answer(scope, receive, send)
        if write:
            self.seen.append(f"신청 {token.subject}, 대신 {actor}")
        await self.desk.app(scope, receive, send)


@asynccontextmanager
async def open_window(
    desk: SupplierDesk, request_id: str
) -> AsyncIterator[tuple[SignedSupplier, Window]]:
    """인증 서버와 창구를 띄우고, 묶음 하나를 맡은 쪽을 준다."""
    auth_sock, sock = bound_socket(), bound_socket()
    auth = AuthServer(
        f"http://127.0.0.1:{auth_sock.getsockname()[1]}",
        author_of=lambda _: ASKED_BY,
    )
    url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    secret = auth.add_client(AGENT, {url: {READ, ORDER}})
    client = AuthClient(auth.url, AGENT, secret)

    async def issue(scope: str) -> dict:
        return await client.token_for_request(request_id, url, scope)

    window = Window(desk, TokenCheck(auth.url, url))
    async with serve(auth.app, auth_sock), serve(window, sock):
        yield SignedSupplier(url, Identity(issue, scope=READ)), window
