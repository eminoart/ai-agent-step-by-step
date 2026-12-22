"""계정 서버가 받은 토큰을 회계 장부 서버로 그대로 넘기면 생기는 일."""

import asyncio
import tempfile

import jwt
from mcp.client.oauth import AuthorizationRequiredError
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token

from agentkit.identity import AuthClient
from agentkit.mcp_client import mcp_tools
from mulpure.access_office import (
    GRANT, READ, access_office, bound_socket, serve
)
from mulpure.db import fresh_db
from mulpure.servers.token_check import TokenCheck, auth_settings


def ledger_server(url: str, issuer: str, check_audience: bool) -> MCPServer:
    """회계 장부 서버. 누가 불렀는지 기록한다."""
    mcp = MCPServer(
        "mulpure-ledger", log_level="CRITICAL",
        token_verifier=TokenCheck(issuer, url, check_audience),
        auth=auth_settings(issuer, url, "access:read"),
    )

    @mcp.tool()
    def add_user(employee_id: str) -> str:
        """장부 사용자를 더한다."""
        token = get_access_token()
        return f"장부 기록: 부른 쪽 {token.client_id}, 주체 {token.subject}"

    return mcp


async def call_ledger(url: str, token: str) -> str:
    async def use() -> str:
        return token

    try:
        async with mcp_tools(url, {}, token=use) as tools:
            result = await tools[0].run({"employee_id": "E104"})
            return result.text
    except AuthorizationRequiredError as error:
        return f"거절됨: {error}"


def show_claims(token: str, url: str) -> None:
    """토큰 글자는 빼고, 적힌 것만 풀어 보여 준다."""
    claims = jwt.decode(token, options={"verify_signature": False})
    claims["aud"] = claims["aud"].replace(url, "http://127.0.0.1:<포트>/mcp")
    print("신청자를 대신하는 토큰에 적힌 것")
    for name in ("sub", "act", "aud", "scope"):
        print(f"  {name}: {claims[name]}")
    print()


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = f"{folder}/mulpure.db"
        fresh_db(path).close()
        async with access_office(path) as office:
            sock = bound_socket()
            url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
            careless_sock = bound_socket()
            careless = f"http://127.0.0.1:{careless_sock.getsockname()[1]}/mcp"
            issuer = office.auth.url
            strict_app = ledger_server(url, issuer, True)
            careless_app = ledger_server(careless, issuer, False)
            # 계정 서버도 장부 서버 앞에서는 클라이언트 하나
            secret = office.auth.add_client("accounts-server", {url: {READ}})
            accounts = AuthClient(issuer, "accounts-server", secret)

            received = (await office.agent.token_for_request(
                "A-10", office.accounts_url, f"{READ} {GRANT}"
            ))["access_token"]
            show_claims(received, office.accounts_url)
            own = (await accounts.own_token(url, READ))["access_token"]
            options = {"json_response": True, "stateless_http": True}
            async with (
                serve(strict_app.streamable_http_app(**options), sock),
                serve(
                    careless_app.streamable_http_app(**options),
                    careless_sock,
                ),
            ):
                print("받은 토큰을 그대로 넘김")
                print("  대상을 확인하는 장부 서버 ->",
                      await call_ledger(url, received))
                print("  확인하지 않는 장부 서버 ->",
                      await call_ledger(careless, received))
                print("계정 서버가 장부 서버용 토큰을 따로 받음")
                print("  대상을 확인하는 장부 서버 ->",
                      await call_ledger(url, own))


if __name__ == "__main__":
    asyncio.run(main())
