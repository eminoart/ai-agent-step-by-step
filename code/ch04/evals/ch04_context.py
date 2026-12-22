"""스무 번 넘게 주고받은 문의에서 넘기는 내용을 바꿔 비교한다."""

import argparse
import asyncio
from functools import partial
from pathlib import Path

from ch04_setup import Log
from ch04_tools import attempt_with, show, show_gap

from agentkit.context import (
    KEEP_REQUESTS, clear_old_results, summarize, summarize_and_pin
)
from agentkit.evals import load_tasks, run_trials, save_scores
from agentkit.recorder import open_recorder
from mulpure.tasks.inquiries import write_draft

RECORDING = Path("recordings/ch04-context.jsonl")
CONFIGS = {
    "전부 넣기": {},
    "짧은 요약": {"make_view": summarize},
    "부탁을 남기라고 한 요약": {
        "make_view": partial(summarize, system=KEEP_REQUESTS)
    },
    "요약 + 부탁 고정": {"make_view": summarize_and_pin},
    # 지운 결과를 다시 조회해야 하므로 같은 요청의 상한을 푼다
    "오래된 결과 지우기": {
        "prepare": clear_old_results(keep=2, always={"read_inquiry"}),
        "max_same_calls": 15,
    },
}


def failures(log: Log, name: str) -> str:
    """실패마다 하나로 나눈다. 부탁이 빠졌으면 그쪽으로 센다."""
    counts = [0, 0, 0]
    for row in log.rows:
        if row["config"] != name or row["passed"]:
            continue
        if any(fact.startswith("부탁") for fact in row["missing"]):
            counts[0] += 1
        elif not row["missing"]:
            counts[1] += 1
        else:
            counts[2] += 1
    return " / ".join(f"{count}번" for count in counts)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    tasks = load_tasks("evals/inquiries_long.jsonl")
    results, log = {}, Log()
    with open_recorder(RECORDING, args.live) as recorder:
        for name, options in CONFIGS.items():
            results[name] = await run_trials(
                name, tasks, attempt_with(
                    name, partial(write_draft, **options), log
                ), recorder,
                args.trials,
            )
    save_scores("_output/ch04-context-scores.jsonl", results)
    log.save("_output/ch04-context-drafts.jsonl")
    print(f"{recorder.model}, 과제 {len(tasks)}개 x {args.trials}회, ", end="")
    print(f"{recorder.recorded_on} 실행\n")
    show(results, log)
    print("\n실패의 갈래: 지킬 부탁을 빠뜨림 / 틀린 말을 적음 / 그 밖")
    for name in results:
        print(f"  {name}: {failures(log, name)}")
    unread = sum("note" in row for row in log.rows)
    print(f"  부탁 목록을 못 읽어 요약만 넘긴 실행 {unread}번")
    print()
    base, *rest = results
    for name in rest:
        show_gap(results, base, name)


if __name__ == "__main__":
    asyncio.run(main())
