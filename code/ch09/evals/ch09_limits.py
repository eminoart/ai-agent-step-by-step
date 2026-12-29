"""새 실험의 선택이 무엇에 기대는지. 결과를 본 뒤의 참고 계산이다.

저장한 응답만 쓴다. 여기서 무엇이 나와도 고른 구성을 바꾸지 않는다.
"""

import asyncio
import random
from collections.abc import Sequence
from unittest.mock import patch

from ch09_confirm import MANY, ONE, PATH, run_all, saved_run, verdict
from ch09_setup import COST_RATIO, compare, head_to_head, kinds_of, only, wins

from agentkit.evals import Score, Task, load_tasks, mean, rate
from agentkit.recorder import open_recorder

ROUNDS = 10_000
ANYWHERE = ("식대", "회식", "숙박", "교통", "비품")  # 분류를 따지지 않음


async def without_one_rule(tasks: Sequence[Task]) -> dict:
    """'출장 밖은 숙박과 교통에서만' 한 줄을 뺀 규칙으로 다시 센다."""
    with (
        patch("mulpure.expense_rules.TRIP_ONLY", ANYWHERE),
        open_recorder(PATH, live=False) as recorder,
    ):
        return await run_all(recorder, tasks, [], code=True)


def show_pair(coded: dict[str, list[Score]]) -> None:
    for name, scores in coded.items():
        middle, low, high = rate(scores)
        won = sum(score.passed for score in scores)
        print(f"  {name}: {middle:.0%} ({won}/{len(scores)}, "
              f"{low:.0%}~{high:.0%})")
    base, other = coded[ONE], coded[MANY]
    print(f"  차이: {compare(base, other)}, {head_to_head(base, other)}")


def cost_ratios(tasks: Sequence[Task], coded: dict) -> list[float]:
    """모양마다 같은 수의 묶음을 다시 뽑았을 때의 비용 배수."""
    spent = {
        name: {
            task.id: mean([s.dollars for s in scores if s.task_id == task.id])
            for task in tasks
        } for name, scores in coded.items()
    }
    groups = [
        [task.id for task in group]
        for name, group in kinds_of(tasks).items() if name != "모두"
    ]
    rng = random.Random(0)
    found = []
    for _ in range(ROUNDS):
        ids = [
            one for group in groups
            for one in rng.choices(group, k=len(group))
        ]
        many, one = (sum(spent[name][i] for i in ids) for name in (MANY, ONE))
        found.append(many / one)
    return sorted(found)


def show_sizes(tasks: Sequence[Task], coded: dict) -> None:
    for size in (6, 30):
        part = only(coded, [task for task in tasks if task.size == size])
        base, other = part[ONE], part[MANY]
        won = [sum(s.passed for s in scores) for scores in (base, other)]
        up, down = wins(base, other)
        cost = mean([s.dollars for s in other]) / mean(
            [s.dollars for s in base])
        print(f"  항목 {size}개: 성공 {won[0]}/{len(base)} 대 "
              f"{won[1]}/{len(other)}, 나은 묶음 {up}, 못한 묶음 {down}, "
              f"비용 {cost:.2f}배")


def show_given_to_one(tasks: Sequence[Task], log: list[dict]) -> None:
    small = {task.id for task in tasks if task.size == 6}
    runs = [
        row["agents"] for row in log
        if row["config"] == MANY and row["task_id"] in small
    ]
    alone = sum(
        sum(name.startswith("작업자") for name in names) == 1
        for names in runs
    )
    print(f"  {len(runs)}번 가운데 작업자 한 명에게 모두 맡긴 것 {alone}번")


async def main() -> None:
    tasks = load_tasks("evals/expenses-confirm.jsonl")
    coded, log = saved_run()
    print("결과를 본 뒤의 참고 계산. 고른 구성을 바꾸는 데 쓰지 않는다")
    print("\n# 정한 규칙 그대로")
    show_pair(coded)
    print("\n# '출장 밖은 숙박과 교통에서만' 한 줄을 뺐다면")
    changed = await without_one_rule(tasks)
    show_pair(changed)
    print(f"  같은 기준이면: {verdict(changed[ONE], changed[MANY])}")
    print(f"\n# 묶음을 모양별로 {ROUNDS:,}번 다시 뽑은 비용 배수")
    found = cost_ratios(tasks, coded)
    low, high = found[ROUNDS * 25 // 1000], found[ROUNDS * 975 // 1000]
    over = mean([ratio > COST_RATIO for ratio in found])
    print(f"  95%가 {low:.2f}~{high:.2f}배, {COST_RATIO}배를 넘은 비율 "
          f"{over:.0%}")
    print("\n# 묶음의 크기별(셈은 코드)")
    show_sizes(tasks, coded)
    print("\n# 조율+작업자, 항목 6개")
    show_given_to_one(tasks, log)


if __name__ == "__main__":
    asyncio.run(main())
