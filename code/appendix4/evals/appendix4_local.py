"""같은 과제를 내 컴퓨터나 사내 서버의 모델로 잰다.

예: uv run python evals/appendix4_local.py --live --model gemma4:e4b
    사내 서버는 --url http://사내주소:11434/v1 을 더한다.
기준은 README의 '공개 모델로 다시 잰 약속'에 있다.
"""

import argparse
import asyncio
import os
import random
import re
from collections import Counter
from pathlib import Path
from statistics import median

from agentkit.evals import (
    Score, Task, cautions, difference, grid, load_tasks, save_scores,
)
from agentkit.llm import (
    LOCAL_URL, PRICES, LocalLLM, Reply, Request, cost_usd
)
from agentkit.recorder import Recorder
from appendix4_logs import FINAL, SHAPES, attempt_with, show, verdict
from mulpure.log_answers import is_right, last_line

QUIET = "말없이 자르기"
MAX_OUTPUT = 4096  # 끝없이 쓰는 답을 끊는다. 끊긴 답은 실패


class PlainLLM(LocalLLM):
    """빼도 되는 인자의 모양을 풀어 보낸다. 고를 수 있는 값은 그대로다.

    pydantic은 `Kind | None`을 anyOf로 적는데, gemma4를 띄운 Ollama는
    anyOf를 빈칸으로 바꿔 모델이 고를 값을 보지 못한다.
    """

    async def ask(self, request: Request) -> Reply:
        tools = [
            tool.model_copy(update={"parameters": plain(tool.parameters)})
            for tool in request.tools
        ]
        return await super().ask(request.model_copy(update={"tools": tools}))


def plain(schema: dict) -> dict:
    """anyOf [무엇, null]을 '무엇'으로 바꾼다."""
    fields = {}
    for name, field in schema["properties"].items():
        kinds = [k for k in field.get("anyOf", []) if k != {"type": "null"}]
        if len(kinds) == 1:
            rest = {k: v for k, v in field.items()
                    if k not in ("anyOf", "default")}
            field = {**kinds[0], **rest}
        fields[name] = field
    return {**schema, "properties": fields}


def local_llm(model: str, url: str, think: bool) -> LocalLLM:
    llm = PlainLLM(model, url, think)
    llm.extra = {**llm.extra, "max_output_tokens": MAX_OUTPUT}
    if key := os.getenv("LOCAL_API_KEY"):  # 키를 받는 사내 서버일 때만
        llm._client.api_key = key
    return llm


async def run_all(
    names: list[str], tasks: list[Task], recorder: Recorder, trials: int
) -> tuple[dict[str, list[Score]], list[str]]:
    """한 바퀴씩, 구성을 번갈아 돈다. 멈춰도 구성마다 같은 만큼 남는다."""
    results: dict[str, list[Score]] = {name: [] for name in names}
    shrunk = []
    for trial in range(1, trials + 1):
        # 도중에 멈춰도 한 종류에 쏠리지 않게 섞는다. 순서는 늘 같다
        for task in random.Random(trial).sample(tasks, len(tasks)):
            for name in names:
                run = Watched(recorder.run(f"{name}/{task.id}", trial))
                state, passed, checks = await attempt_with(
                    SHAPES[name]
                )(task, run)
                score = Score(
                    task_id=task.id, trial=trial, passed=passed,
                    checks=checks, status=state.status, answer=state.answer,
                    model_calls=state.model_calls, seconds=run.seconds,
                    dollars=cost_usd(state.usage, recorder.model),
                )
                results[name].append(score)
                if run.shrank:
                    shrunk.append(f"{name} {task.id}#{trial}")
                if recorder.llm is not None:
                    mark = "O" if passed else "x"
                    print(f"{name} {task.id}#{trial} {mark} "
                          f"{run.seconds:.0f}초", flush=True)
    place = [task.id for task in tasks]
    for scores in results.values():
        scores.sort(key=lambda s: (place.index(s.task_id), s.trial))
    return results, shrunk


class Watched:
    """읽은 토큰이 앞 걸음보다 줄면 서버가 앞을 잘라 낸 것이다."""

    def __init__(self, run):
        self.run, self.model = run, run.model
        self.last, self.shrank = 0, False

    @property
    def seconds(self) -> float:
        return self.run.seconds

    async def ask(self, request):
        reply = await self.run.ask(request)
        if reply.usage.input:  # 서버 오류에는 토큰 수가 없음
            self.shrank |= reply.usage.input < self.last
            self.last = reply.usage.input
        return reply


def only_date_missing(line: str, expect: dict) -> bool:
    """'14:20'처럼 날짜만 빠졌고 나머지는 모두 맞은 답인가."""
    if "time" not in expect or re.search(r"\d\d-\d\d", line):
        return False
    day = expect["time"].split()[0]
    return is_right(re.sub(r"\d\d:\d\d", day + r" \g<0>", line), expect)


def show_dates(tasks: list[Task], scores: list[Score]) -> None:
    expect = {task.id: task.expect for task in tasks}
    count = sum(
        only_date_missing(last_line(score.answer), expect[score.task_id])
        for score in scores
    )
    passed = sum(score.passed for score in scores)
    print(f"  날짜만 빠진 답 {count}번. 맞다고 치면 "
          f"{passed + count}/{len(scores)}(판정에는 쓰지 않음)")


def show_time(scores: list[Score]) -> None:
    seconds = sorted(score.seconds for score in scores)
    p95 = seconds[int(len(seconds) * 0.95)]
    print(f"  실행당 모델 대기 중앙값 {median(seconds):.0f}초, 95번째 "
          f"{p95:.0f}초, 멈춘 까닭 "
          f"{dict(Counter(score.status for score in scores))}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--url", default=LOCAL_URL)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--dev", action="store_true", help="개발용 과제")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--think", action="store_true", help="생각을 켬")
    parser.add_argument("--all", action="store_true", help="네 구성 모두")
    parser.add_argument("--final", action="store_true", help="완성본만")
    args = parser.parse_args()
    PRICES.setdefault(args.model, (0, 0, 0))  # 컴퓨터 값은 세지 않음
    part = "dev" if args.dev else "main"
    safe = re.sub(r"[^\w.-]", "-", args.model)
    safe += "-think" if args.think else ""
    stem = f"appendix4-local-{safe}-{part}"
    names = list(SHAPES) if args.all else [QUIET, FINAL]
    names = [FINAL] if args.final else names
    tasks = load_tasks(f"evals/logs-{part}.jsonl")
    llm = local_llm(args.model, args.url, args.think) if args.live else None

    path = Path(f"recordings/{stem}.jsonl")
    with Recorder(path, llm, args.model if llm else "") as recorder:
        results, shrunk = await run_all(names, tasks, recorder, args.trials)
    print(f"과제 {len(tasks)}개 x {args.trials}번, {recorder.model}, "
          f"{recorder.recorded_on} 실행")
    for name, scores in results.items():
        show(name, tasks, scores)
        show_dates(tasks, scores)
        show_time(scores)
    for name in names[:-1]:
        gap, low, high = difference(results[name], results[FINAL])
        print(f"\n{FINAL}에서 {name}를 뺀 차이 {gap * 100:+.0f}%포인트 "
              f"(95% 구간 {low * 100:+.0f}~{high * 100:+.0f}): "
              f"{verdict(low, high)}")
    print(f"앞이 잘린 실행: {', '.join(shrunk) or '없음'}")
    for name, scores in results.items():
        print(f"\n{name}: 과제마다\n{grid(scores)}")
    print(f"\n{cautions(results)}")
    save_scores(f"_output/{stem}.jsonl", results)


if __name__ == "__main__":
    asyncio.run(main())
