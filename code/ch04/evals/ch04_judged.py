"""틀린 초안을 읽고 고친 두 가지: 지시문 두 줄과 도구 결과."""

import argparse
import asyncio
from functools import partial
from pathlib import Path

from ch04_setup import Log
from ch04_tools import attempt_with, show, show_gap

from agentkit.evals import load_tasks, run_trials, save_scores
from agentkit.recorder import open_recorder
from mulpure.tasks.inquiries import SYSTEM, write_draft

RECORDING = Path("recordings/ch04-judged.jsonl")
LONGER = SYSTEM + """
규칙이 다른 규칙을 가리키면 그 규칙도 찾아 읽는다.
기한이 있으면 지금 시각과 견주어 지났는지 먼저 계산한다."""

CONFIGS = {
    "고치기 전": partial(write_draft, judged=False),
    "지시문에 두 줄": partial(write_draft, judged=False, system=LONGER),
    "도구 결과를 고침": write_draft,
}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    old = load_tasks("evals/inquiries.jsonl")
    new = load_tasks("evals/inquiries_more.jsonl")
    log, results = Log(), {}
    with open_recorder(RECORDING, args.live) as recorder:
        for name, write in CONFIGS.items():
            results[name] = await run_trials(
                name, old + new, attempt_with(name, write, log), recorder,
                args.trials,
            )
    save_scores("_output/ch04-judged-scores.jsonl", results)
    log.save("_output/ch04-judged-drafts.jsonl")
    print(f"{recorder.model}, 과제 {len(old)}+{len(new)}개 x ", end="")
    print(f"{args.trials}회, {recorder.recorded_on} 실행\n")
    show(results, log)
    before, *rest = results
    for name in rest:
        show_gap(results, before, name)
    show_gap(results, *rest)

    print("\n고치기로 한 뒤에 새로 쓴 과제만")
    ids = {task.id for task in new}
    for name, scores in results.items():
        marks = [score.passed for score in scores if score.task_id in ids]
        print(f"  {name}: {len(marks)}번 중 {sum(marks)}번")


if __name__ == "__main__":
    asyncio.run(main())
