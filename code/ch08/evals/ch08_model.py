"""답이 끊긴 뒤 모델이 스스로 다시 부르면 어떻게 되는지 잰다."""

import argparse
import asyncio
from collections import Counter
from pathlib import Path

from ch08_faults import LOST, one_run, resend

from agentkit.effects import run_once
from agentkit.evals import load_tasks, report, run_trials, save_scores
from agentkit.recorder import open_recorder
from mulpure.tasks.purchase import KEYS

RECORDING = Path("recordings/ch08-model.jsonl")
SUMMED = ("사람이 정리할 건수", "빠진 발주", "사람에게 알린 실행")

CONFIGS = {
    "오류만 알림": lambda inner, log, supplier: resend(
        inner, lambda call, state: "", tries=1
    ),
    # 모델의 요청 번호는 실행마다 겹칠 수 있어 실행 번호를 붙임
    "모델의 요청 번호를 키로": lambda inner, log, supplier: resend(
        inner, lambda call, state: f"{state.meta['run_id']}/{call.id}"
    ),
    "업무에서 만든 키, 기록, 확인, 취소": lambda inner, log, supplier: run_once(
        inner, log, KEYS, supplier.find, pause=0.01
    ),
}


def attempt_with(make, total: Counter):
    async def attempt(task, llm):
        state, found = await one_run(make, task, llm)
        lost = [
            call.args for call, result in state.finished_calls()
            if result.text == LOST
        ]
        orders = [
            call.args for call, _ in state.finished_calls()
            if call.name == "place_order"
        ]
        again = any(orders.count(args) > 1 for args in lost)
        # 중복이 없고, 사람이 볼 일이 있을 때만 알렸으면 성공
        trouble = bool(found["사람이 정리할 건수"] or found["빠진 발주"])
        told = bool(found["사람에게 알린 실행"])
        total.update({what: found[what] for what in SUMMED})
        total["알린 답이 결론 한 줄뿐인 실행"] += (
            state.answer.strip() == "결론: 확인 필요"
        )
        passed = found["중복 발주"] == 0 and told == trouble
        return state, passed, {
            "중복 발주가 난 실행": found["중복 발주"] > 0,
            "답이 끊긴 뒤 모델이 다시 부름": again,
            "알리지 않고 지나감": bool(found["알리지 않고 지나간 실행"]),
        }

    return attempt


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    live = parser.parse_args().live
    tasks = load_tasks("evals/purchase.jsonl")
    results, totals = {}, {}
    with open_recorder(RECORDING, live) as recorder:
        for name, make in CONFIGS.items():
            totals[name] = Counter()
            results[name] = await run_trials(
                name, tasks, attempt_with(make, totals[name]), recorder
            )
    print(f"{recorder.model}, 과제 {len(tasks)}개 x 5회, ", end="")
    print(f"{recorder.recorded_on} 실행")
    for name, scores in results.items():
        print(report(name, scores))
        for check in scores[0].checks:
            hits = [s for s in scores if s.checks[check]]
            print(f"  {check} {len(hits)}번", sorted({s.task_id for s in hits}))
        for what, count in totals[name].items():
            print(f"  {what}: {count}")
    save_scores("_output/ch08-model-scores.jsonl", results)


if __name__ == "__main__":
    asyncio.run(main())
