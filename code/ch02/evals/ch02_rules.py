"""짧은 지시문과 확인 순서를 적은 지시문을 같은 과제로 비교한다."""

import argparse
import asyncio
import random
from pathlib import Path

from agentkit.evals import (
    Score, Task, by_task, cautions, difference, grid, load_tasks, mean,
    rate, report, run_trials, save_scores,
)
from agentkit.recorder import RecordedRun, open_recorder
from agentkit.state import RunState
from mulpure.db import fresh_db
from mulpure.tasks.rules import (
    SHORT, STEPS, answer_rules, opened_rules, read_conclusion
)

RECORDING = Path("recordings/ch02-rules.jsonl")
CONFIGS = {"짧은 지시문": SHORT, "확인 순서 지시문": STEPS}
TRIALS = 5


def attempt_with(system: str):
    async def attempt(
        task: Task, llm: RecordedRun
    ) -> tuple[RunState, bool, dict[str, bool]]:
        state = await answer_rules(
            task.employee_id, task.question, llm, fresh_db(), system
        )
        passed = read_conclusion(state.answer) == task.expect
        opened = set(task.needs) <= opened_rules(state)
        return state, passed, {
            "필요한 규정을 엶": opened,
            "맞고 규정도 엶": passed and opened,
        }

    return attempt


def percent(values: tuple) -> str:
    middle, low, high = values
    return f"{middle:.0%} (95% 구간 {low:.0%}~{high:.0%})"


def show_paths(name: str, scores: list[Score]) -> None:
    by_line = [  # 검색에 나온 한 줄만 보고 맞힘
        s for s in scores if s.passed and not s.checks["필요한 규정을 엶"]
    ]
    print(f"{name}")
    print(f"  필요한 규정을 엶 {percent(rate(scores, '필요한 규정을 엶'))}")
    print(f"  맞고 규정도 엶 {percent(rate(scores, '맞고 규정도 엶'))}")
    print(f"  규정을 열지 않고 맞힌 실행 {len(by_line)}번")


def show_small_samples(short: list[Score], steps: list[Score]) -> None:
    """적게 실행했다면 어느 쪽을 골랐을까."""
    print("\n한 번씩만 실행했다면 (30개 가운데 성공)")
    for trial in range(1, TRIALS + 1):
        counts = [
            sum(s.passed for s in scores if s.trial == trial)
            for scores in (short, steps)
        ]
        print(f"  {trial}번째 시도: 짧은 {counts[0]}, 순서 {counts[1]}")

    first = [
        by_task([s for s in scores if s.trial == 1])
        for scores in (short, steps)
    ]
    for size in (5, 10):
        rng = random.Random(0)
        picks = {"짧은 쪽": 0, "순서 쪽": 0, "같음": 0}
        for _ in range(1000):
            tasks = rng.sample(sorted(first[0]), size)
            gap = mean([first[1][t] - first[0][t] for t in tasks])
            key = "같음" if gap == 0 else "순서 쪽" if gap > 0 else "짧은 쪽"
            picks[key] += 1
        print(f"  과제 {size}개만 1,000번 뽑으면 앞선 쪽: {picks}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    tasks = load_tasks("evals/rules.jsonl")
    results: dict[str, list[Score]] = {}
    with open_recorder(RECORDING, args.live) as recorder:
        for name, system in CONFIGS.items():
            results[name] = await run_trials(
                name, tasks, attempt_with(system), recorder, TRIALS
            )
    save_scores("_output/ch02-scores.jsonl", results)

    print(f"{recorder.model}, 과제 {len(tasks)}개 x {TRIALS}회, ", end="")
    print(f"{recorder.recorded_on} 실행\n")
    for name, scores in results.items():
        print(report(name, scores))
    short, steps = results.values()
    gap, low, high = difference(short, steps)
    print(f"차이(순서 - 짧은) {gap * 100:+.0f}%포인트 ", end="")
    print(f"(95% 구간 {low * 100:+.0f}~{high * 100:+.0f})\n")
    for name, scores in results.items():
        show_paths(name, scores)
    show_small_samples(short, steps)
    for name, scores in results.items():
        print(f"\n{name}: 과제마다 다섯 번\n{grid(scores)}")
    print(f"\n{cautions(results)}")


if __name__ == "__main__":
    asyncio.run(main())
