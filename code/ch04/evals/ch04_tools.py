"""API를 옮긴 도구, 업무 단위 도구, 고친 오류 메시지를 비교한다."""

import argparse
import asyncio
from collections import Counter
from functools import partial
from pathlib import Path

from ch04_setup import Log, write_with_api

from agentkit.evals import (
    Score, difference, load_tasks, report, run_trials, save_scores
)
from agentkit.recorder import open_recorder
from mulpure.db import fresh_db
from mulpure.tasks.inquiries import write_draft

RECORDING = Path("recordings/ch04-tools.jsonl")


# judged는 이 결과를 읽고 나서 만든 장치라 여기서는 끈다(ch04_judged.py)
CONFIGS = {
    "API 그대로": write_with_api,
    "업무 단위": partial(write_draft, helpful=False, judged=False),
    "업무 단위 + 오류 메시지": partial(write_draft, judged=False),
}


def attempt_with(name: str, write, log: Log):
    async def attempt(task, llm):
        db = fresh_db()
        state = await write(task.id, llm, db)
        return state, *log.add(name, task, llm.trial, state, db)

    return attempt


def show(results: dict[str, list[Score]], log: Log) -> None:
    for name, scores in results.items():
        print(report(name, scores))
        print(log.summary(name))
        for check in scores[0].checks:
            hits = sum(score.checks[check] for score in scores)
            print(f"  {check}: {hits}번")
        failed = sorted({s.task_id for s in scores if not s.passed})
        print(f"  한 번이라도 실패한 과제 {failed}")
        stops = Counter(s.status for s in scores if s.status != "done")
        print(f"  답 없이 끝난 실행 {dict(stops) or '없음'}")


def show_gap(results: dict[str, list[Score]], base: str, name: str):
    gap, low, high = difference(results[base], results[name])
    print(f"{name} - {base}: {gap * 100:+.0f}%포인트 ", end="")
    print(f"(95% 구간 {low * 100:+.0f}~{high * 100:+.0f})")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    tasks = load_tasks("evals/inquiries.jsonl")
    results, log = {}, Log()
    with open_recorder(RECORDING, args.live) as recorder:
        for name, write in CONFIGS.items():
            results[name] = await run_trials(
                name, tasks, attempt_with(name, write, log), recorder,
                args.trials,
            )
    save_scores("_output/ch04-tools-scores.jsonl", results)
    log.save("_output/ch04-tools-drafts.jsonl")
    print(f"{recorder.model}, 과제 {len(tasks)}개 x {args.trials}회, ", end="")
    print(f"{recorder.recorded_on} 실행\n")
    show(results, log)
    first, second, third = results
    show_gap(results, first, second)
    show_gap(results, second, third)


if __name__ == "__main__":
    asyncio.run(main())
