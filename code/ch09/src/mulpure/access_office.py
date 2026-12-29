"""인증 서버와 계정 서버를 내 컴퓨터의 HTTP로 띄웠다가 함께 끝낸다."""

import asyncio
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass

import uvicorn
from mcp.server import MCPServer
from starlette.applications import Starlette

from agentkit.identity import AuthClient
from mulpure.auth_server import AuthServer
from mulpure.db import connect
from mulpure.servers.accounts import AGENT, accounts_server

READ, GRANT, ADMIN = "access:read", "access:grant", "access:admin"


@dataclass
class Office:
    auth: AuthServer
    accounts_url: str
    agent: AuthClient  # 에이전트 전용 계정
    admin: AuthClient  # 여러 팀이 돌려 쓰는 관리자 계정


def bound_socket() -> socket.socket:
    """포트를 잡아 둔 채로 넘긴다. 함께 여럿을 띄워도 겹치지 않는다."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    return sock


@asynccontextmanager
async def serve(app: Starlette, sock: socket.socket) -> AsyncIterator[None]:
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        if task.done():
            raise RuntimeError("서버를 띄우지 못함")
        await asyncio.sleep(0.01)
    try:
        yield
    finally:
        server.should_exit = True
        await task


@asynccontextmanager
async def access_office(
    db_path: str, make: Callable[[str, str, str], MCPServer] = accounts_server
) -> AsyncIterator[Office]:
    """포트, 서명 키, 비밀값은 실행할 때마다 새로 만든다."""

    def author_of(request_id: str) -> str | None:
        with closing(connect(db_path)) as db:
            row = db.execute(
                "SELECT employee_id FROM access_requests"
                " WHERE request_id = ?", [request_id],
            ).fetchone()
        return row["employee_id"] if row else None

    auth_sock, accounts_sock = bound_socket(), bound_socket()
    auth = AuthServer(
        f"http://127.0.0.1:{auth_sock.getsockname()[1]}", author_of
    )
    url = f"http://127.0.0.1:{accounts_sock.getsockname()[1]}/mcp"
    agent = AuthClient(
        auth.url, AGENT, auth.add_client(AGENT, {url: {READ, GRANT}})
    )
    admin = AuthClient(
        auth.url, "it-admin",
        auth.add_client("it-admin", {url: {READ, ADMIN}}),
    )
    mcp = make(db_path, url, auth.url)
    app = mcp.streamable_http_app(json_response=True, stateless_http=True)
    async with serve(auth.app, auth_sock), serve(app, accounts_sock):
        yield Office(auth, url, agent, admin)
