"""주문 서버를 띄워 도구 목록을 보고 하나를 부른다. 모델은 안 부른다.

쓰는 법: call_tool.py 도구이름 인자=값 인자=값
"""

import asyncio
import sys

from agentkit.mcp_client import mcp_tools
from mulpure.db import fresh_db
from mulpure.tasks.orders import ORDER_EFFECTS, stdio_server


async def main(name: str, *pairs: str) -> None:
    fresh_db("mulpure.db").close()
    server = stdio_server(
        "mulpure.servers.orders", {"MULPURE_DB": "mulpure.db"}
    )
    async with mcp_tools(server, ORDER_EFFECTS) as tools:
        for tool in tools:
            print(f"{tool.name} ({tool.effect}): {tool.spec.description}")
        by_name = {tool.name: tool for tool in tools}
        if name not in by_name:
            print(f"\n{name}: 서버에 없는 도구")
            return
        args = dict(pair.split("=", 1) for pair in pairs)
        result = await by_name[name].run(args)
        print(f"\n{'오류' if result.is_error else '결과'}: {result.text}")


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
