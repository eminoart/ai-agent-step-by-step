"""같은 경비 묶음을 에이전트 하나와 여럿으로 대조해 비교한다."""

import argparse
import asyncio

from ch09_setup import (
    MAX_TOKENS, TRIALS, attempt_with, save_log, show_all
)

from agentkit.evals import (
    Score, grid, load_tasks, run_trials, save_scores
)
from agentkit.recorder import open_recorder
from mulpure.tasks.expenses import CONFIGS


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    mark, trials = ("-pilot", 2) if args.pilot else ("", TRIALS)
    tasks = load_tasks(f"evals/expenses{mark}.jsonl")
    results: dict[str, list[Score]] = {}
    log: list[dict] = []
    path = f"recordings/ch09-team{mark}.jsonl"
    with open_recorder(path, args.live) as recorder:
        for name, config in CONFIGS.items():
            results[name] = await run_trials(
                name, tasks, attempt_with(name, config, log),
                recorder, trials,
            )
    save_scores(f"_output/ch09-team{mark}-scores.jsonl", results)
    save_log(f"_output/ch09-team{mark}-items.jsonl", log)

    print(f"{recorder.model}, 묶음 {len(tasks)}개 x {trials}회, ", end="")
    print(f"{recorder.recorded_on} 실행")
    print(f"항목 수마다 정한 토큰 상한 {MAX_TOKENS}")
    show_all(tasks, results, log)
    for name, scores in results.items():
        print(f"\n{name}: 묶음마다 {trials}번\n{grid(scores)}")


if __name__ == "__main__":
    asyncio.run(main())
