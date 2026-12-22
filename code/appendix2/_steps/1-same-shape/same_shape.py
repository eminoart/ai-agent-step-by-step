"""모델만 바꿔 같은 요청을 보내고, 받은 모양을 견준다."""

import argparse
import asyncio
import json
from pathlib import Path

from agentkit.llm import Message, Request
from agentkit.recorder import Recorder, new_llm
from mulpure.db import fresh_db
from mulpure.tasks.rules import STEPS, rule_tools

MODELS = ["gpt-6-luna", "qwen3.5:4b", "gemma4:e4b"]
REQUEST = Request(
    system=STEPS,
    messages=[Message(
        role="user", text="[사번 E105] 아내가 출산했어요. 휴가 며칠 써요?"
    )],
    tools=[tool.spec for tool in rule_tools(fresh_db())],
)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    live = parser.parse_args().live
    for name in MODELS:
        safe = name.replace(":", "-")
        path = Path(f"recordings/shape-{safe}.jsonl")
        llm = new_llm(name) if live else None
        with Recorder(path, llm, name) as recorder:
            reply = await recorder.run("모양").ask(REQUEST)
        print(name)
        for part in reply.message.raw:
            keep = ("type", "name", "arguments", "role", "status")
            row = {key: part[key] for key in keep if key in part}
            print("  받은 것:", json.dumps(row, ensure_ascii=False))
        for call in reply.message.calls:
            print(f"  읽은 요청: {call.name} {call.args}")


if __name__ == "__main__":
    asyncio.run(main())
