"""저장한 실행 하나를 걸음마다 본다. 실패를 읽을 때 쓴다.

예: uv run python evals/appendix4_show.py "말없이 자르기" t08 1
"""

import argparse
import asyncio

from agentkit.evals import load_tasks
from agentkit.recorder import open_recorder
from appendix4_logs import EXTRA, LOG, SHAPES, shape_of
from mulpure.log_answers import is_right, last_line
from mulpure.tasks.logs import answer_logs, show_step


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("shape", choices=[*SHAPES, EXTRA])
    parser.add_argument("task")
    parser.add_argument("trial", type=int, nargs="?", default=1)
    parser.add_argument("--model", default="gpt-6-luna")
    args = parser.parse_args()
    tasks = {task.id: task for task in load_tasks("evals/logs-main.jsonl")}
    task = tasks[args.task]
    print(f"[{args.shape}] {task.question}")
    path = f"recordings/appendix4-{args.model}-main.jsonl"
    with open_recorder(path, live=False) as recorder:
        state = await answer_logs(
            task.question, recorder.run(f"{args.shape}/{task.id}", args.trial),
            LOG, shape_of(args.shape), watch=show_step,
        )
    right = is_right(last_line(state.answer), task.expect)
    print("채점:", "성공" if right else "실패", "| 정답", task.expect)


if __name__ == "__main__":
    asyncio.run(main())
