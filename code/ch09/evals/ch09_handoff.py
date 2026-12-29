"""조율 담당이 견줄 짝을 갈라 맡겼을 때 얼마나 찾았는지 센다.

모델은 새로 부르지 않는다. ch09_team.py의 응답을 다시 본다.
"""

import asyncio
from collections import Counter, defaultdict

from ch09_setup import TRIALS, attempt_with

from agentkit.evals import load_tasks, run_trials
from agentkit.recorder import open_recorder
from mulpure.db import fresh_db
from mulpure.tasks.expenses import lead_and_workers


def pairs_in(task) -> list[tuple[str, set[str]]]:
    """이어진 문제의 짝: 문제 종류, 날짜, 가게가 같은 두 항목."""
    db, groups = fresh_db(), defaultdict(set)
    for charge_id, kind in task.expect.items():
        row = db.execute(
            "SELECT charged_on, shop FROM charges WHERE charge_id = ?",
            [charge_id],
        ).fetchone()
        groups[kind, row["charged_on"], row["shop"]].add(charge_id)
    return [(key[0], ids) for key, ids in groups.items()]


async def main() -> None:
    tasks = load_tasks("evals/expenses.jsonl")
    tasks = [task for task in tasks if task.kind == "이어진"]
    plans, log = {}, []
    run = attempt_with("조율+작업자", lead_and_workers, log)

    async def attempt(task, llm):
        state, *rest = await run(task, llm)
        plans[task.id, llm.trial] = [
            set(ids) for call, _ in state.finished_calls()
            if call.name == "assign" for ids in call.args["groups"]
        ]
        return state, *rest

    with open_recorder("recordings/ch09-team.jsonl", live=False) as recorder:
        await run_trials("조율+작업자", tasks, attempt, recorder, TRIALS)

    total, found = Counter(), Counter()
    for task in tasks:
        for row in (r for r in log if r["task_id"] == task.id):
            groups = plans[task.id, row["trial"]]
            for kind, ids in pairs_in(task):
                kept = any(ids <= group for group in groups)
                key = task.size, kind, "한 작업자" if kept else "갈라짐"
                total[key] += 1
                found[key] += not ids & set(row["missed"])
    print(f"{recorder.model}, {recorder.recorded_on}에 저장한 응답")
    print("짝을 맡긴 방식: 두 항목을 모두 바르게 판정한 짝 / 모든 짝")
    for key in sorted(total):
        size, kind, how = key
        print(f"  항목 {size}개, {kind}, {how}: {found[key]}/{total[key]}")


if __name__ == "__main__":
    asyncio.run(main())
