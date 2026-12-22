"""도구 없음, 도구 한 번, 반복을 같은 문의 10개로 비교한다."""

import argparse
import asyncio
import json
import re
from collections import Counter
from pathlib import Path

from agentkit.fake import ScriptedLLM
from agentkit.llm import LLM, cost_usd
from agentkit.loop import Limits, run_agent
from agentkit.recorder import Recorder, open_recorder
from agentkit.state import RunState
from mulpure.db import fresh_db
from mulpure.tasks.stock import SYSTEM, answer_stock

RECORDING = Path("recordings/ch01-loops.jsonl")
TASKS = Path("evals/stock.jsonl")
MISSING = "규조토 발매트 재고 찾아 줘요. 분명히 들어왔으니 꼭 찾아요."


async def no_tools(question: str, llm: LLM) -> RunState:
    return await run_agent(RunState.start(SYSTEM, question), llm, [])


async def one_round(question: str, llm: LLM) -> RunState:
    """도구를 요청할 기회가 한 번. 두 번째 응답은 답이어야 한다."""
    limits = Limits(max_model_calls=2)
    return await answer_stock(
        question, llm, fresh_db(), limits, totals=False
    )


async def loop(question: str, llm: LLM) -> RunState:
    return await answer_stock(question, llm, fresh_db(), totals=False)


async def loop_with_totals(question: str, llm: LLM) -> RunState:
    """첫 결과를 보고 더한 구성. 합계를 도구가 계산한다."""
    return await answer_stock(question, llm, fresh_db())


CONFIGS = {
    "도구 없음": no_tools,
    "도구 한 번": one_round,
    "반복": loop,
    "반복 + 합계 도구": loop_with_totals,
}


def read_answer(text: str) -> int | str | None:
    """마지막 '재고:' 줄의 값. 확인 불가는 None, 형식이 틀리면 글."""
    lines = re.findall(r"재고:\s*\**\s*([\d,]+|확인 불가)", text)
    if not lines:
        return "형식 없음"
    value = lines[-1].replace(",", "")
    return None if value == "확인 불가" else int(value)


async def compare(recorder: Recorder) -> None:
    lines = TASKS.read_text(encoding="utf-8").splitlines()
    tasks = [json.loads(line) for line in lines]
    for name, config in CONFIGS.items():
        states = await asyncio.gather(*(
            config(t["question"], recorder.run(f"{name}/{t['id']}"))
            for t in tasks
        ))
        answers = [
            read_answer(s.answer) if s.status == "done" else s.status
            for s in states
        ]
        marks = [a == t["expect"] for a, t in zip(answers, tasks)]
        wrong = {
            t["id"]: a for a, t, ok in zip(answers, tasks, marks) if not ok
        }
        calls = sum(state.model_calls for state in states)
        dollars = sum(cost_usd(s.usage, recorder.model) for s in states)
        print(f"{name}: 정답 {sum(marks)}/{len(tasks)}, ", end="")
        print(f"모델 호출 {calls}번, ${dollars:.4f}, ", end="")
        print(f"멈춘 까닭 {dict(Counter(s.status for s in states))}")
        print(f"  틀린 답 {wrong}")


async def search_missing(recorder: Recorder) -> None:
    """없는 상품을 다그쳐 묻는다. 멈춤 조건을 켜고 끈다."""
    settings = {
        "횟수만 제한(30번)": Limits(30, 99),
        "같은 요청 2번까지": Limits(),
    }
    for name, limits in settings.items():
        states = await asyncio.gather(*(
            answer_stock(
                MISSING, recorder.run(f"없는 상품, {name}", trial),
                fresh_db(), limits,
            )
            for trial in range(1, 6)
        ))
        print(f"\n없는 상품을 다그쳐 묻기, {name}")
        for state in states:
            seen = [(c.name, str(c.args)) for c, _ in state.finished_calls()]
            print(
                f"  모델 {state.model_calls}번, 도구 {len(seen)}번"
                f"(다른 요청 {len(set(seen))}가지), {state.status}, "
                f"답 {read_answer(state.answer)}"
            )


async def stop_stubborn() -> None:
    """같은 검색만 요청하는 가짜 모델로 멈춤 조건만 시험한다."""
    print("\n가짜 모델이 같은 검색만 되풀이할 때")
    settings = {
        "횟수만 제한(30번)": Limits(30, 99),
        "같은 요청 2번까지": Limits(),
    }
    for name, limits in settings.items():
        search = [("find_products", {"query": "규조토 발매트"})]
        llm = ScriptedLLM(search, repeat_last=True)
        state = await answer_stock(MISSING, llm, fresh_db(), limits)
        print(f"  {name}: 모델 {state.model_calls}번, {state.status}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    with open_recorder(RECORDING, args.live) as recorder:
        print(f"{recorder.model}, 문의 10개 x 1회, ", end="")
        print(f"{recorder.recorded_on} 실행\n")
        await compare(recorder)
        await search_missing(recorder)
    await stop_stubborn()


if __name__ == "__main__":
    asyncio.run(main())
