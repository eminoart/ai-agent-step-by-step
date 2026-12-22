"""같은 조회의 결과가 도구에 따라 어떻게 다른지 본다. 모델은 안 쓴다."""

import asyncio
import json

from mulpure.event_log import open_log
from mulpure.tasks.logs import Shape, log_tools

CALL = {
    "start": "2026-12-13 00:00", "end": "2026-12-14 00:00",
    "kind": "결제", "status": "오류",
}
SHAPES = {
    "모두 보내기": Shape(max_rows=None, tells_cut=False, counts=False),
    "말없이 자르기": Shape(tells_cut=False, counts=False),
    "잘렸다고 알리기": Shape(counts=False),
    "집계와 안내까지": Shape(),
}


async def main() -> None:
    log = open_log()
    for name, shape in SHAPES.items():
        find, *count = log_tools(log, shape)
        result = json.loads((await find.run(CALL)).text)
        print(f"[{name}] {len(result['rows'])}행", end="")
        print(f", 마지막 행 {result['rows'][-1][:19]}")
        print(f"  note: {result.get('note', '(없음)')}")
        if count:
            by_store = await count[0].run({**CALL, "group_by": "매장"})
            print(f"  count_events: {by_store.text[:70]}...")


if __name__ == "__main__":
    asyncio.run(main())
