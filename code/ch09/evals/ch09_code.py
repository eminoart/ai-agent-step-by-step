"""첫 실험의 응답을 다시 보며, 셈으로 끝나는 판정만 코드로 바꾼다.

모델은 새로 부르지 않는다. ch09_team.py의 응답을 쓴다.
--full은 결과를 본 뒤 완성한 규칙으로 계산한다. 근거로 쓰지 않는다.
"""

import argparse
import asyncio

import first_rules
from ch09_setup import (
    BASE, TRIALS, attempt_with, kinds_of, save_log, show_all, show_gaps,
    then_code,
)

from agentkit.evals import Score, load_tasks, run_trials, save_scores
from agentkit.recorder import open_recorder
from mulpure import expense_rules
from mulpure.tasks.expenses import CONFIGS


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    names, rules, mark = (BASE, "하나", "조율+작업자"), first_rules, ""
    if args.full:
        names, rules, mark = tuple(CONFIGS), expense_rules, "-full"
    tasks = load_tasks("evals/expenses.jsonl")
    results: dict[str, list[Score]] = {}
    log: list[dict] = []

    async def score(label, name, config):
        results[label] = await run_trials(
            name, tasks, attempt_with(label, config, log), recorder, TRIALS,
        )

    with open_recorder("recordings/ch09-team.jsonl", live=False) as recorder:
        await score(BASE, BASE, CONFIGS[BASE])
        for name in names:
            config = then_code(CONFIGS[name], rules.settle)
            await score(f"{name}, 셈은 코드", name, config)
    save_scores(f"_output/ch09-code{mark}-scores.jsonl", results)
    save_log(f"_output/ch09-code{mark}-items.jsonl", log)
    if args.full:
        print("첫 실험의 결과를 본 뒤 규칙을 완성해 다시 계산한 값(참고용)")
    print(f"{recorder.model}, 묶음 {len(tasks)}개 x {TRIALS}회, ", end="")
    print(f"{recorder.recorded_on}에 저장한 응답")
    show_all(tasks, results, log)
    print("\n# 셈을 코드로 옮긴 뒤에도 나누면 나아지나")
    results.pop(BASE)
    for title, group in kinds_of(tasks).items():
        print(f"\n## {title}")
        show_gaps(group, results, log, f"{BASE}, 셈은 코드")


if __name__ == "__main__":
    asyncio.run(main())
