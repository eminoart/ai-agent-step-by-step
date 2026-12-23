"""로그를 찍는 때마다 답이 오는지, 찍은 줄이 어디로 갔는지 본다."""

import asyncio
import logging
import sys
import tempfile
import time
from pathlib import Path
from typing import TextIO

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import ValidationError

SERVER = Path(__file__).with_name("noisy_server.py")
CASES = [
    "찍지 않음", "도구 안에서", "도구 안에서 바로 내보냄",
    "시작 전에 한 줄", "시작 전에 줄바꿈 없이",
]
WAIT = 30  # agentkit이 쓰는 응답 제한(초)


class ShortErrors(logging.Handler):
    """클라이언트 오류를 Traceback 대신 못 읽은 줄과 함께 한 줄로 찍는다."""

    def emit(self, record: logging.LogRecord) -> None:
        message = f"  클라이언트 오류: {record.getMessage()}"
        error = record.exc_info[1] if record.exc_info else None
        if isinstance(error, ValidationError):
            message += f"\n    읽지 못한 줄: {error.errors()[0]['input'][:40]}"
        print(message)


async def ping(case: str, errlog: TextIO) -> str:
    server = StdioServerParameters(
        command=sys.executable, args=[str(SERVER), case],
        env={"PYTHONUTF8": "1"},  # Windows에서도 UTF-8로 찍게 함
    )
    transport = stdio_client(server, errlog=errlog)
    async with Client(transport, read_timeout_seconds=WAIT) as client:
        result = await client.call_tool("ping", {})
        version = client.protocol_version
        return f"{result.content[0].text} (프로토콜 {version})"


async def main() -> None:
    logging.basicConfig(level=logging.WARNING, handlers=[ShortErrors()])
    for case in CASES:
        print(case)
        started = time.perf_counter()
        with tempfile.TemporaryFile("w+", encoding="utf-8") as errlog:
            outcome = await ping(case, errlog)
            seconds = time.perf_counter() - started
            errlog.seek(0)
            for line in errlog:
                print(f"  서버의 표준 오류: {line.rstrip()}")
        print(f"  답: {outcome}, {seconds:.1f}초", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
