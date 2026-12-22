"""새로 부르기와 다시 보기를 비교하고, 답이 얼마나 다른지 센다."""

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

from agentkit.llm import Message, Reply, Request, ToolSpec, cost_usd
from agentkit.recorder import Recorder, open_recorder

RECORDING = Path("recordings/ch00-replay.jsonl")
TRIALS = 10

FIND = ToolSpec(
    name="find_products",
    description="상품 이름으로 상품을 찾는다.",
    parameters={
        "type": "object",
        "properties": {"query": {"type": "string"}},
        "required": ["query"],
    },
)
ASK = "대나무 도마 큰 거 재고 확인해 줄 수 있어요?"
WRITE = "품절된 도마를 찾는 손님에게 보낼 안내 한 문장을 써 줘."


REQUESTS = {
    "도구 요청": Request(
        messages=[Message(role="user", text=ASK)], tools=[FIND]
    ),
    "안내문": Request(messages=[Message(role="user", text=WRITE)]),
}


def output_of(reply: Reply) -> str:
    """비교할 출력: 도구 요청이 있으면 이름과 인자, 없으면 글."""
    calls = [[c.name, c.args] for c in reply.message.calls]
    if calls:
        return json.dumps(calls, ensure_ascii=False, sort_keys=True)
    return reply.message.text


async def ask_all(
    recorder: Recorder, use_trial: bool = True
) -> dict[str, list[Reply]]:
    replies: dict[str, list[Reply]] = {}
    for name, request in REQUESTS.items():
        replies[name] = []
        for trial in range(1, TRIALS + 1):
            run = recorder.run(name, trial if use_trial else 1)
            replies[name].append(await run.ask(request))
    return replies


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    if parser.parse_args().live:
        with open_recorder(RECORDING, live=True) as recorder:
            await ask_all(recorder)

    started = time.perf_counter()
    with open_recorder(RECORDING, live=False) as recorder:
        first = await ask_all(recorder)
    replay_seconds = time.perf_counter() - started
    with open_recorder(RECORDING, live=False) as recorder:
        second = await ask_all(recorder)
        same_trial = await ask_all(recorder, use_trial=False)

    print(f"{recorder.model}, 요청 2종 x {TRIALS}회, ", end="")
    print(f"{recorder.recorded_on} 실행\n")
    for name, replies in first.items():
        kinds = len({output_of(reply) for reply in replies})
        seconds = statistics.median(reply.seconds for reply in replies)
        print(f"{name}: 출력 {kinds}가지, 중앙값 {seconds:.2f}초")
    print("\n시도 번호를 빼고 다시 보기")
    for name, replies in same_trial.items():
        kinds = len({output_of(reply) for reply in replies})
        print(f"{name}: 출력 {kinds}가지")

    every = [reply for replies in first.values() for reply in replies]
    dollars = sum(cost_usd(reply.usage, reply.model) for reply in every)
    live_seconds = sum(reply.seconds for reply in every)
    print(f"\n새로 부르기: {live_seconds:.2f}초, ${dollars:.5f}")
    print(f"다시 보기: {replay_seconds:.2f}초, $0")
    print("두 번 다시 본 출력이 같은가:", first == second)


if __name__ == "__main__":
    asyncio.run(main())
