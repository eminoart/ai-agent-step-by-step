"""행을 자르지 않고 그대로 보내면 무슨 일이 생기는지 한 번씩 본다."""

import argparse
import asyncio
import json

from openai import APIStatusError

from agentkit.llm import Message, Request, cost_usd
from agentkit.recorder import new_llm
from mulpure.event_log import open_log
from mulpure.tasks.logs import COLUMNS

QUESTION = "이 기록은 모두 몇 행인가요? 숫자만 답합니다.\n"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    live = parser.parse_args().live
    log = open_log().execute(f"SELECT {COLUMNS} FROM events").fetchall()
    for count in (50, 1000, 8000, len(log)):
        text = json.dumps(
            {"rows": [", ".join(row) for row in log[:count]]},
            ensure_ascii=False,
        )
        print(f"{count:,}행: {len(text):,}자", end="")
        if not live:
            print()
            continue
        llm = new_llm("gpt-6-luna")
        message = Message(role="user", text=QUESTION + text)
        request = Request(messages=[message])
        try:
            reply = await llm.ask(request)
        except APIStatusError as error:
            print(f"\n  거절됨 {error.status_code}: {str(error)[:300]}")
            continue
        dollars = cost_usd(reply.usage, llm.model)
        print(f", 입력 {reply.usage.input:,}토큰, ${dollars:.4f}, "
              f"{reply.seconds:.0f}초, 모델의 답 {reply.message.text!r}")


if __name__ == "__main__":
    asyncio.run(main())
