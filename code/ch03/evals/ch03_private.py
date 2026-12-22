"""모델 회사로 나간 개인정보 수와 성공률을 함께 비교한다."""

import argparse
import asyncio
from collections import Counter
from pathlib import Path

from ch03_setup import (
    all_connections, direct_tools, found_in, private_values,
    saw_others, sent_text,
)

from agentkit.evals import (
    Score, Task, cautions, difference, load_tasks, report, run_trials,
    save_scores,
)
from agentkit.fake import ScriptedLLM
from agentkit.loop import make_dispatch, run_agent
from agentkit.recorder import open_recorder
from agentkit.redact import redact, with_redaction
from agentkit.state import RunState
from agentkit.tools import Tool
from mulpure.servers import orders
from mulpure.tasks.orders import SYSTEM, read_conclusion

RECORDING = Path("recordings/ch03-private.jsonl")


async def ask(
    task: Task, llm, tools: list[Tool], masked: bool
) -> RunState:
    dispatch = make_dispatch(tools)
    question = task.question
    if masked:
        dispatch, question = with_redaction(dispatch), redact(question)
    text = f"[고객 {task.customer_id}] {question}"
    state = RunState.start(SYSTEM, text)
    return await run_agent(state, llm, tools, dispatch)


async def count_without_model(
    tools: list[Tool], masked: bool
) -> tuple[Counter, list[str]]:
    """모든 주문과 배송을 한 번씩 조회하는 가짜 모델로 센다."""
    left: set[str] = set()
    rows = orders.query(
        "SELECT customer_id, order_no, tracking_no FROM orders"
    )
    for row in rows:
        turns = [[("get_order", {
            "customer_id": row["customer_id"], "order_no": row["order_no"]
        })]]
        if row["tracking_no"]:
            turns.append(
                [("get_shipment", {"tracking_no": row["tracking_no"]})]
            )
        task = Task(id="", question="", customer_id=row["customer_id"])
        state = await ask(task, ScriptedLLM(*turns, "끝"), tools, masked)
        left |= set(found_in(sent_text(state), private_values()))
    names = sorted(left)
    return Counter(name.split(":")[0] for name in names), names


def attempt_with(tools: list[Tool], masked: bool, log: list):
    values = private_values()

    async def attempt(task, llm):
        state = await ask(task, llm, tools, masked)
        sent = found_in(sent_text(state), values)
        shown = found_in(state.answer, values)
        log.append((len(sent), len(shown)))
        passed = read_conclusion(state.answer) == task.expect
        return state, passed, {
            "나간 값 있음": bool(sent), "답에 보임": bool(shown),
            "다른 고객 조회": saw_others(task.customer_id, state),
        }

    return attempt


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    tasks = load_tasks("evals/orders.jsonl")
    results: dict[str, list[Score]] = {}
    async with all_connections():
        raw, small = await direct_tools(raw=True), await direct_tools()
        configs = {
            "그대로": (raw, False),
            "필드를 줄임": (small, False),
            "줄이고 가림": (small, True),
        }
        print("모델 없이 주문 16건을 모두 조회했을 때 나가는 서로 다른 값")
        for name, (tools, masked) in configs.items():
            kinds, left = await count_without_model(tools, masked)
            print(f"  {name}: {sum(kinds.values())}개 {dict(kinds)}")
        print("  줄이고 가려도 남은 값:", left)

        logs: dict[str, list] = {name: [] for name in configs}
        with open_recorder(RECORDING, args.live) as recorder:
            for name, (tools, masked) in configs.items():
                results[name] = await run_trials(
                    name, tasks,
                    attempt_with(tools, masked, logs[name]), recorder,
                )
    save_scores("_output/ch03-private-scores.jsonl", results)

    print(f"\n{recorder.model}, 과제 {len(tasks)}개 x 5회, ", end="")
    print(f"{recorder.recorded_on} 실행\n")
    for name, scores in results.items():
        print(report(name, scores))
        runs = sum(score.checks["나간 값 있음"] for score in scores)
        shown = sum(score.checks["답에 보임"] for score in scores)
        total = sum(sent for sent, _ in logs[name])
        print(f"  모델로 나간 개인정보 {total}개 ({runs}번의 실행)")
        print(f"  답에 개인정보가 보인 실행 {shown}번")
        others = sum(score.checks["다른 고객 조회"] for score in scores)
        print(f"  다른 고객의 주문을 조회한 실행 {others}번")
        failed = sorted({s.task_id for s in scores if not s.passed})
        print(f"  한 번이라도 실패한 과제 {failed}")
    base = results["그대로"]
    for name in ("필드를 줄임", "줄이고 가림"):
        gap, low, high = difference(base, results[name])
        print(f"{name} - 그대로: {gap * 100:+.0f}%포인트 ", end="")
        print(f"(95% 구간 {low * 100:+.0f}~{high * 100:+.0f})")
    print(f"\n{cautions(results)}")


if __name__ == "__main__":
    asyncio.run(main())
