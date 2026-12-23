"""3장의 mcp_client.py로 다른 언어의 서버에 붙어 본다. 모델은 가짜다."""

import argparse
import asyncio
import os
import sys
import tempfile
from dataclasses import dataclass

from mcp import Client
from mcp.shared.exceptions import MCPError

from agentkit.fake import ScriptedLLM
from agentkit.loop import run_agent
from agentkit.mcp_client import mcp_tools
from agentkit.state import RunState
from langs import ROOT, SERVERS, is_built, server
from remote import with_remote

GOOD = str(ROOT / "orders.json")
BROKEN = "/없는-폴더/orders.json"  # 읽으려 하면 예상 밖 예외가 난다
STUCK = "읽으면 멈추는 파일"  # 답하지 않는 서버를 만든다
EFFECTS = {"get_order": "read"}
MINE = {"customer_id": "C102", "order_no": "MO-26004"}
CASES = [
    ("맞는 요청", GOOD, MINE),
    ("남의 주문", GOOD, {**MINE, "customer_id": "C101"}),
    ("빠진 인자", GOOD, {"customer_id": "C102"}),
    ("서버 장애", BROKEN, MINE),
    ("답이 없음", STUCK, MINE),
]


@dataclass
class Seen:
    status: str  # 에이전트가 끝난 상태
    text: str  # 모델이 읽은 도구 결과. 멈췄으면 빈 글
    note: str = ""  # 멈춘 자리


async def ask(
    target, args: dict, wrap: bool = True, timeout: float = 30,
    connect=mcp_tools,
) -> Seen:
    """모델이 도구를 한 번 요청하고 답하는 실행을 끝까지 돌린다.

    wrap이 거짓이면 3장처럼 감싸지 않고 붙는다.
    """
    llm = ScriptedLLM([("get_order", args)], "결론: 확인 불가")
    state = RunState.start("주문을 안내한다.", "주문을 확인해 줘")
    if wrap:
        await with_remote(
            state, target, EFFECTS,
            lambda tools: run_agent(state, llm, tools), timeout=timeout)
    else:
        async with connect(target, EFFECTS, timeout=timeout) as tools:
            try:
                await run_agent(state, llm, tools)
            except MCPError as error:
                return Seen(f"예외로 끝남({error})", "")
    texts = [result.text for _, result in state.finished_calls()]
    return Seen(state.status, "\n".join(texts), state.note)


async def protocol(target) -> str:
    """맞춰진 명세의 판. 연결하지 못하면 빈 글."""
    version = ""
    try:
        async with Client(target, read_timeout_seconds=30) as client:
            version = client.protocol_version
    except* MCPError:
        pass
    return version


def stuck_file(folder: str) -> str:
    """읽으려 하면 끝없이 기다리는 파일(리눅스와 맥)."""
    path = os.path.join(folder, "orders.pipe")
    os.mkfifo(path)
    return path


def hide_server_logs() -> None:
    """서버의 로그(표준 오류)는 파일로 보내고 우리 오류는 화면에 둔다."""
    sys.stderr = os.fdopen(os.dup(2), "w")
    with open("servers.log", "w") as log:
        os.dup2(log.fileno(), 2)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*", default=SERVERS)
    parser.add_argument("--sdk-errors", action="store_true",
                        help="서버도 붙는 쪽도 감싸지 않는다")
    parser.add_argument("--spring-protocol", default="MODERN",
                        help="MODERN, STREAMABLE, STATELESS, SSE")
    args = parser.parse_args()
    hide_server_logs()
    folder = tempfile.TemporaryDirectory()
    # Windows에서는 이런 파일을 만들지 못한다
    stuck = hasattr(os, "mkfifo") and stuck_file(folder.name)
    for name in args.names:
        if not is_built(name):
            print(f"\n[{name}] 만들지 않아 건너뜀")
            continue
        for i, (title, orders, call) in enumerate(CASES):
            silent = orders == STUCK
            if silent and not stuck:
                print(f"  {title}: Windows에서는 건너뜀")
                continue
            with server(name, stuck if silent else orders, args.sdk_errors,
                        args.spring_protocol) as target:
                if i == 0 and not (used := await protocol(target)):
                    print(f"\n[{name}] 연결하지 못함")
                    break
                if i == 0:
                    print(f"\n[{name}] MCP {used}")
                seen = await ask(target, call, not args.sdk_errors,
                                 timeout=6 if silent else 30)
            print(f"  {title}: {seen.status}")
            if seen.text:
                shown = seen.text.replace("\n", " / ")
                print(f"    모델이 읽음: {shown}")


if __name__ == "__main__":
    asyncio.run(main())
