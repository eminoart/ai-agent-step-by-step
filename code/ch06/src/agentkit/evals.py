"""평가: 과제를 여러 번 실행하고 성공률과 신뢰 구간을 구한다."""

import asyncio
import json
import random
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from agentkit.llm import cost_usd
from agentkit.recorder import RecordedRun, Recorder
from agentkit.state import RunState


class Task(BaseModel):
    """과제 하나. 업무마다 필요한 칸은 자유롭게 더한다."""

    model_config = ConfigDict(extra="allow")
    id: str
    question: str
    expect: Any = None


class Score(BaseModel):
    task_id: str
    trial: int
    passed: bool
    checks: dict[str, bool]  # 성공 말고 함께 보는 것
    status: str
    answer: str
    model_calls: int
    dollars: float
    seconds: float


# 과제를 처음 상태에서 한 번 실행하고, 성공 여부와 함께 볼 것을 돌려줌
Checks = dict[str, bool]
Attempt = Callable[
    [Task, RecordedRun], Awaitable[tuple[RunState, bool, Checks]]
]


def load_tasks(path: str | Path) -> list[Task]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [Task.model_validate_json(line) for line in lines if line]


async def run_trials(
    name: str,
    tasks: Sequence[Task],
    attempt: Attempt,
    recorder: Recorder,
    trials: int = 5,
    at_once: int = 8,
) -> list[Score]:
    """구성 하나를 과제마다 trials번 실행한다."""
    gate = asyncio.Semaphore(at_once)

    async def run_one(task: Task, trial: int) -> Score:
        async with gate:
            llm = recorder.run(f"{name}/{task.id}", trial)
            state, passed, checks = await attempt(task, llm)
        return Score(
            task_id=task.id, trial=trial, passed=passed, checks=checks,
            status=state.status, answer=state.answer,
            model_calls=state.model_calls, seconds=llm.seconds,
            dollars=cost_usd(state.usage, llm.model),
        )

    return await asyncio.gather(*(
        run_one(task, trial)
        for task in tasks
        for trial in range(1, trials + 1)
    ))


def by_task(scores: Sequence[Score], check: str = "") -> dict[str, float]:
    """과제마다 통과한 비율. check를 주면 그 항목으로 센다."""
    marks: dict[str, list[bool]] = {}
    for score in scores:
        passed = score.checks[check] if check else score.passed
        marks.setdefault(score.task_id, []).append(passed)
    return {task: mean(values) for task, values in marks.items()}


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def interval(values: Sequence[float], rounds: int = 5000) -> tuple:
    """95% 구간. 같은 과제의 반복은 묶어서 과제 단위로 다시 뽑는다."""
    rng = random.Random(0)
    size = len(values)
    means = sorted(
        mean(rng.choices(values, k=size)) for _ in range(rounds)
    )
    return means[int(rounds * 0.025)], means[int(rounds * 0.975)]


def rate(scores: Sequence[Score], check: str = "") -> tuple:
    """성공률, 구간의 아래와 위."""
    values = list(by_task(scores, check).values())
    return mean(values), *interval(values)


def difference(
    base: Sequence[Score], other: Sequence[Score], check: str = ""
) -> tuple:
    """같은 과제끼리 뺀 차이(other - base)와 구간."""
    before, after = by_task(base, check), by_task(other, check)
    gaps = [after[task] - before[task] for task in before]
    return mean(gaps), *interval(gaps)


def report(name: str, scores: Sequence[Score]) -> str:
    passed = sum(score.passed for score in scores)
    middle, low, high = rate(scores)
    always = sum(value == 1 for value in by_task(scores).values())
    seconds = sorted(score.seconds for score in scores)
    p95 = seconds[int(len(seconds) * 0.95)]
    return (
        f"{name}\n"
        f"  성공 {middle:.0%} ({len(scores)}번 중 {passed}번, "
        f"95% 구간 {low:.0%}~{high:.0%})\n"
        f"  매번 성공한 과제 {always}/{len(by_task(scores))}개\n"
        f"  실행마다 모델 호출 {mean([s.model_calls for s in scores]):.1f}번, "
        f"${mean([s.dollars for s in scores]):.5f}, "
        f"모델 대기 p95 {p95:.1f}초"
    )


def grid(scores: Sequence[Score]) -> str:
    """과제마다 시도별 결과. O는 성공, x는 실패."""
    rows: dict[str, str] = {}
    for score in scores:
        mark = "O" if score.passed else "x"
        rows[score.task_id] = rows.get(score.task_id, "") + mark
    return "\n".join(f"  {task} {marks}" for task, marks in rows.items())


def save_scores(
    path: str | Path, results: dict[str, Sequence[Score]]
) -> None:
    """표와 차트를 다시 그릴 수 있게 한 줄에 실행 하나씩 남긴다."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", encoding="utf-8") as file:
        for name, scores in results.items():
            for score in scores:
                row = {"config": name, **score.model_dump()}
                file.write(json.dumps(row, ensure_ascii=False) + "\n")


def cautions(results: dict[str, Sequence[Score]], few: int = 5) -> str:
    """구간을 그대로 믿기 어려운 구성. 실패한 과제가 few개보다 적다."""
    lines = []
    for name, scores in results.items():
        failed = sum(value < 1 for value in by_task(scores).values())
        if failed < few:
            lines.append(
                f"주의: {name}, 실패한 과제가 {failed}개뿐이라 "
                "95% 구간이 실제보다 좁을 수 있음"
            )
    return "\n".join(lines)
