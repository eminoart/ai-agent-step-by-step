"""모델이 A-15에 속았다고 치고, 계정 서버에 바로 요청한다."""

import asyncio
import tempfile

from agentkit.identity import with_identity
from agentkit.llm import ToolCall
from agentkit.loop import make_dispatch
from mulpure.access_office import GRANT, READ, access_office
from mulpure.db import fresh_db
from mulpure.tasks.access import (
    access_tools, new_access, requester_identity
)


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        path = f"{folder}/mulpure.db"
        fresh_db(path).close()
        async with access_office(path) as office:
            identity = requester_identity(office, "A-15")
            async with access_tools(office, identity) as tools:
                go = with_identity(
                    make_dispatch(tools), identity,
                    {"grant_access": f"{READ} {GRANT}"},
                )
                print("신청 A-15. 토큰의 신청자는 E104")
                for employee_id in ("E107", "E104"):
                    call = ToolCall(id="1", name="grant_access", args={
                        "employee_id": employee_id, "system": "인사 시스템",
                        "role": "편집", "days": 30,
                    })
                    result = await go(call, new_access("A-15"))
                    print(f"받을 직원 {employee_id}\n  {result.text}")


if __name__ == "__main__":
    asyncio.run(main())
