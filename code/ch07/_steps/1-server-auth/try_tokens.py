"""모델 없이 HTTP 요청만으로 계정 서버의 인증을 시험한다."""

import asyncio
import tempfile
from functools import partial

import httpx2
import jwt
from accounts import accounts_server

from mulpure.access_office import GRANT, READ, Office, access_office
from mulpure.db import fresh_db

CALL = {
    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
    "params": {
        "name": "grant_access",
        "arguments": {
            "employee_id": "E104", "system": "재고 시스템", "role": "조회"
        },
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {
                "name": "try-tokens", "version": "1",
            },
            "io.modelcontextprotocol/clientCapabilities": {},
        },
    },
}
HEADERS = {
    "Accept": "application/json, text/event-stream",
    "MCP-Protocol-Version": "2026-07-28",
    "Mcp-Method": "tools/call", "Mcp-Name": "grant_access",
}


async def send(url: str, token: str | None) -> str:
    headers = dict(HEADERS)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx2.AsyncClient() as http:
        answer = await http.post(url, json=CALL, headers=headers)
    body = answer.json()
    if answer.status_code != 200:
        why = body.get("error_description") or body
        return f"{answer.status_code} {body.get('error')}: {why}"
    result = body["result"]
    mark = "도구 오류" if result.get("isError") else "됨"
    return f"200 {mark}: {result['content'][0]['text']}"


def tokens(office: Office) -> dict[str, str | None]:
    """시험할 토큰. 인증 서버가 서명한 것이라 대상과 범위만 다르다."""
    url, both = office.accounts_url, f"{READ} {GRANT}"

    def make(aud=url, scope=both, lifetime=300) -> str:
        return office.auth.issue(
            "access-agent", aud, scope, "access-agent", lifetime
        )

    good = make()
    head, body, sign = good.split(".")
    return {
        "토큰 없음": None,
        "만료됨": make(lifetime=-10),
        "글자를 바꿈": f"{head}.{body[:-2]}xx.{sign}",
        "회계 장부 서버용": make(aud="http://127.0.0.1:9/ledger/mcp"),
        "조회 범위 없음": make(scope="ledger:read"),
        "조회 범위만": make(scope=READ),
        "맞는 토큰": good,
    }


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = f"{folder}/mulpure.db"
        fresh_db(path).close()
        async with access_office(path, make=accounts_server) as office:
            made = tokens(office)
            claims = jwt.decode(
                made["맞는 토큰"], options={"verify_signature": False}
            )
            claims["aud"] = claims["aud"].replace(
                office.accounts_url, "http://127.0.0.1:<포트>/mcp"
            )
            print("토큰에 적힌 것")
            for name in ("sub", "aud", "scope"):
                print(f"  {name}: {claims[name]}")
            print(f"  exp - iat: {claims['exp'] - claims['iat']}초\n")
            for name, token in made.items():
                print(f"{name}\n  {await send(office.accounts_url, token)}")

        careless = partial(accounts_server, check_audience=False)
        async with access_office(path, make=careless) as office:
            print("\n대상을 확인하지 않는 서버에 회계 장부 서버용 토큰")
            token = tokens(office)["회계 장부 서버용"]
            print(f"  {await send(office.accounts_url, token)}")


if __name__ == "__main__":
    asyncio.run(main())
