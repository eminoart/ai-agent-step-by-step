"""한 번씩 실행하고 답만 채점한다. 저장한 응답을 쓴다."""

import asyncio

from agentkit.evals import load_tasks
from agentkit.recorder import open_recorder
from mulpure.db import fresh_db
from mulpure.tasks.rules import SHORT, answer_rules, read_conclusion


async def main() -> None:
    tasks = load_tasks("evals/rules.jsonl")
    passed = 0
    with open_recorder("recordings/ch02-rules.jsonl", live=False) as saved:
        for task in tasks:
            state = await answer_rules(
                task.employee_id, task.question,
                saved.run(f"짧은 지시문/{task.id}"), fresh_db(), SHORT,
            )
            passed += read_conclusion(state.answer) == task.expect
    print(f"정답 {passed}/{len(tasks)}")


if __name__ == "__main__":
    asyncio.run(main())
