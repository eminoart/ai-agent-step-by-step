"""서버 앞에 두는 중계. 환불의 답을 정해 둔 대로 잃어버린다."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

REFUND = b'"name":"refund"'


class Faulty:
    """고장은 환불 요청이 올 때마다 하나씩 꺼내 쓴다.

    cut: 처리했지만 답을 끊음    late: 처리했지만 답이 늦음
    slow: 늦게 처리함
    """

    def __init__(self, faults: list[str], wait: float):
        self.faults = faults
        self.wait = wait  # 늦을 때 걸리는 초
        self.refunds = 0  # 서버로 보낸 환불 요청의 수
        self.answered = 0  # 서버가 답한 환불 요청의 수

    async def relay(self, target, reader, writer) -> None:
        try:
            while request := await read_message(reader):
                fault = ""
                if b"tools/call" in request and REFUND in request:
                    fault = self.faults.pop(0) if self.faults else ""
                    self.refunds += 1
                if fault == "slow":
                    await asyncio.sleep(self.wait)
                answer = await ask_server(target, request)
                self.answered += REFUND in request
                if fault == "cut":
                    break
                if fault == "late":
                    await asyncio.sleep(self.wait)
                writer.write(answer)
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass  # 기다리던 쪽이 먼저 끊음
        finally:
            writer.close()


async def read_message(reader: asyncio.StreamReader) -> bytes:
    """HTTP 요청 하나. 연결이 끝났으면 빈 글."""
    try:
        head = await reader.readuntil(b"\r\n\r\n")
    except asyncio.IncompleteReadError:
        return b""
    size = 0
    for line in head.split(b"\r\n"):
        name, _, value = line.partition(b":")
        if name.lower() == b"content-length":
            size = int(value)
    return head + await reader.readexactly(size)


async def ask_server(target, request: bytes) -> bytes:
    """요청을 보내고 연결이 끝날 때까지 답을 모두 받는다."""
    reader, writer = await asyncio.open_connection(*target)
    first, rest = request.split(b"\r\n", 1)
    writer.write(first + b"\r\nConnection: close\r\n" + rest)
    await writer.drain()
    answer = await reader.read()
    writer.close()
    return answer


@asynccontextmanager
async def faulty(
    url: str, faults: list[str], wait: float = 0
) -> AsyncIterator[tuple[str, Faulty]]:
    """중계를 띄우고 (붙을 주소, 중계)를 준다."""
    parts = urlsplit(url)
    target = parts.hostname, parts.port
    box = Faulty(list(faults), wait)
    server = await asyncio.start_server(
        lambda r, w: box.relay(target, r, w), "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}{parts.path}", box
    finally:
        server.close()
