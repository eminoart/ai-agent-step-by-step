"""표준 출력에 로그를 찍는 stdio 서버. 찍는 때를 골라 시험한다."""

import sys

from mcp.server import MCPServer

mcp = MCPServer("noisy", log_level="ERROR")
WHEN = sys.argv[1]


@mcp.tool()
def ping() -> str:
    """살아 있는지 답한다."""
    if WHEN == "도구 안에서":
        print("도구 실행 로그")
    if WHEN == "도구 안에서 바로 내보냄":
        print("도구 실행 로그", flush=True)
    return "pong"


if WHEN == "시작 전에 한 줄":
    print("서버 준비 로그", flush=True)
if WHEN == "시작 전에 줄바꿈 없이":
    print("서버 준비 중... ", end="", flush=True)
mcp.run("stdio")
