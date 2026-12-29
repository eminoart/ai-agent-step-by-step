"""새 묶음으로 두 구성을 다시 잰다. 기준은 새로 부르기 전에 정했다.

두 구성 모두 같은 코드 규칙(mulpure/expense_rules.py)으로 끝낸다.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from ch09_setup import (
    COST_RATIO, MARGIN, TIME_RATIO, TRIALS, attempt_with, kinds_of, only,
    ratios, save_log, show_config, show_gaps, then_code, wins,
)

from agentkit.evals import (
    Score, Task, cautions, difference, grid, load_tasks, rate, run_trials,
    save_scores,
)
from agentkit.recorder import MissingRecording, Recorder, open_recorder
from mulpure.expense_rules import settle
from mulpure.tasks.expenses import CONFIGS

PATH = "recordings/ch09-confirm.jsonl"
# 부를 때 센 점수. 보고는 이것으로 하고, 다시 보기는 확인으로 쓴다
SCORES = "_output/ch09-confirm-scores.jsonl"
ITEMS = "_output/ch09-confirm-items.jsonl"
NAMES = ("하나+검토", "조율+작업자")  # 새로 부르는 것은 둘뿐
# 주 비교는 이 둘 하나뿐이다. 나머지는 모두 보조다
ONE, MANY = "하나+검토, 셈은 코드", "조율+작업자, 셈은 코드"
MIN_SPLIT = 6  # 승패가 갈린 묶음이 이보다 적으면 결론을 내지 않음


async def run_all(
    recorder: Recorder, tasks: list[Task], log: list[dict], code: bool
) -> dict[str, list[Score]]:
    results = {}
    for name in NAMES:
        config = CONFIGS[name]
        label = f"{name}, 셈은 코드" if code else name
        config = then_code(config, settle) if code else config
        results[label] = await run_trials(
            name, tasks, attempt_with(label, config, log), recorder, TRIALS
        )
    return results


def verdict(base: list[Score], other: list[Score]) -> str:
    """미리 정한 기준. 나눈 구성은 모두 넘어야 고른다."""
    _, low, high = difference(base, other)
    low, high = round(low, 9), round(high, 9)  # 소수 오차를 없앰
    won, lost = wins(base, other)
    cost, time = ratios(base, other)
    enough = won + lost >= MIN_SPLIT
    better = enough and low > 0 and won > lost
    faster = low >= -MARGIN and time <= TIME_RATIO
    if (better or faster) and cost <= COST_RATIO:
        return "나눈 구성을 고른다"
    if better or faster:
        return "나은 점은 있으나 비용 상한을 넘어 하나+검토를 둔다"
    if enough and high < 0 and lost > won:
        return "나눈 구성이 더 틀렸다. 하나+검토를 둔다"
    return "어느 쪽이 나은지 가리지 못했다. 하나+검토를 둔다"


def show_main(recorder, tasks, coded, log) -> None:
    print(f"{recorder.model}, 새 묶음 {len(tasks)}개 x {TRIALS}회, ", end="")
    print(f"{recorder.recorded_on} 실행")
    print("\n# 주 비교")
    for name, scores in coded.items():
        show_config(name, scores, log, tasks)
    show_gaps(tasks, coded, log, ONE, judge=False)
    cost, time = ratios(coded[ONE], coded[MANY])
    print(f"비용 {cost:.2f}배(상한 {COST_RATIO}배), 시간 {time:.2f}배")
    print(f"미리 정한 기준에 따라: {verdict(coded[ONE], coded[MANY])}")
    print(f"\n묶음마다 {TRIALS}번. 갈린 묶음의 수가 구간보다 솔직하다")
    print(f"{ONE}\n{grid(coded[ONE])}\n{MANY}\n{grid(coded[MANY])}")


def show_others(tasks, coded, plain, log) -> None:
    print("\n# 보조 비교. 여기서 무엇이 나와도 위의 선택을 바꾸지 않는다")
    for title, results in (("셈은 코드", coded), ("모델이 판정", plain)):
        base = next(iter(results))  # 하나+검토
        for kind, group in kinds_of(tasks).items():
            print(f"\n## {title}, {kind}: 묶음 {len(group)}개")
            for name, scores in only(results, group).items():
                print("  {}: 성공 {:.0%} ({:.0%}~{:.0%})".format(
                    name, *rate(scores)))
            show_gaps(group, results, log, base, judge=False)
    print("\n# 코드의 효과(같은 응답)")
    for name in NAMES:
        gap = difference(plain[name], coded[f"{name}, 셈은 코드"])
        print("  {}: {:+.0%}포인트 ({:+.0%}~{:+.0%})".format(name, *gap))
    print("\n" + (cautions(coded | plain) or "주의할 구성 없음"))


def saved_run() -> tuple[dict[str, list[Score]], list[dict]]:
    """부를 때 남긴 점수와 항목."""
    coded: dict[str, list[Score]] = {ONE: [], MANY: []}
    for line in Path(SCORES).read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        coded[row.pop("config")].append(Score.model_validate(row))
    lines = Path(ITEMS).read_text(encoding="utf-8").splitlines()
    return coded, [json.loads(line) for line in lines]


def differing(before: list[Score], after: list[Score]) -> int:
    pairs = zip(before, after, strict=True)
    return sum(one.passed != two.passed for one, two in pairs)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    tasks = load_tasks("evals/expenses-confirm.jsonl")
    if args.live:
        log: list[dict] = []
        with open_recorder(PATH, live=True) as recorder:
            coded = await run_all(recorder, tasks, log, code=True)
        save_scores(SCORES, coded)
        save_log(ITEMS, log)
    # 주 비교와 판정은 부를 때 센 점수로 먼저 낸다
    with open_recorder(PATH, live=False) as recorder:
        coded, log = saved_run()
        show_main(recorder, tasks, coded, log)
        print("보조 비교를 계산합니다(1분쯤)", file=sys.stderr)
        try:  # 여기부터는 같은 응답을 다시 보며 두 가지로 센다
            again = await run_all(recorder, tasks, [], code=True)
            plain = await run_all(recorder, tasks, log, code=False)
        except MissingRecording as error:
            print("\n다시 보기가 멈춤. 두 작업자가 같은 항목을 맡았거나 토큰")
            print("상한에 닿으면 순서가 달라질 수 있다. 위의 판정은 그대로 쓴다")
            return print(f"보조 비교는 내지 못함: {error}")
    changed = sum(differing(coded[name], again[name]) for name in coded)
    print(f"\n다시 본 점수가 부를 때와 다른 실행 {changed}번")
    show_others(tasks, coded, plain, log)


if __name__ == "__main__":
    asyncio.run(main())
