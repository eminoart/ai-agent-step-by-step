"""같은 도구를 직접, stdio, HTTP로 붙여 성공률과 시간을 비교한다."""

import argparse
import asyncio
import time
from pathlib import Path

from ch03_setup import all_connections, saw_others

from agentkit.evals import (
    Score, cautions, difference, load_tasks, report, run_trials,
    save_scores,
)
from agentkit.recorder import open_recorder
from agentkit.tools import Tool
from mulpure.tasks.orders import answer_orders, read_conclusion

RECORDING = Path("recordings/ch03-connect.jsonl")
CALLS = 300
ARGS = {"customer_id": "C101", "order_no": "MO-26001"}


def attempt_with(tools: list[Tool]):
    async def attempt(task, llm):
        state = await answer_orders(
            task.customer_id, task.question, llm, tools
        )
        others = saw_others(task.customer_id, state)
        passed = read_conclusion(state.answer) == task.expect
        return state, passed, {"다른 고객 조회": others}

    return attempt


async def measure(tools: list[Tool]) -> tuple[float, float]:
    """모델 없이 주문 조회만 되풀이한 시간(밀리초): 중앙값, p95."""
    get_order = next(tool for tool in tools if tool.name == "get_order")
    for _ in range(10):  # 첫 호출의 준비 시간은 뺌
        await get_order.run(ARGS)
    spent = []
    for _ in range(CALLS):
        started = time.perf_counter()
        await get_order.run(ARGS)
        spent.append((time.perf_counter() - started) * 1000)
    spent.sort()
    return spent[CALLS // 2], spent[int(CALLS * 0.95)]


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    tasks = load_tasks("evals/orders.jsonl")
    results: dict[str, list[Score]] = {}
    times: dict[str, tuple[float, float]] = {}
    async with all_connections() as connections:
        with open_recorder(RECORDING, args.live) as recorder:
            for name, tools in connections.items():
                results[name] = await run_trials(
                    name, tasks, attempt_with(tools), recorder
                )
        for name, tools in connections.items():
            times[name] = await measure(tools)
    save_scores("_output/ch03-connect-scores.jsonl", results)

    print(f"{recorder.model}, 과제 {len(tasks)}개 x 5회, ", end="")
    print(f"{recorder.recorded_on} 실행\n")
    for name, scores in results.items():
        print(report(name, scores))
        others = sum(score.checks["다른 고객 조회"] for score in scores)
        failed = sorted({s.task_id for s in scores if not s.passed})
        print(f"  다른 고객의 주문을 조회한 실행 {others}번")
        print(f"  한 번이라도 실패한 과제 {failed}")
    base, *rest = results
    for name in rest:
        gap, low, high = difference(results[base], results[name])
        print(f"{name} - {base}: {gap * 100:+.0f}%포인트 ", end="")
        print(f"(95% 구간 {low * 100:+.0f}~{high * 100:+.0f})")

    print(f"\n주문 조회 한 번에 걸린 시간 ({CALLS}번, 이 컴퓨터)")
    for name, (middle, p95) in times.items():
        print(f"  {name}: 중앙값 {middle:.1f}ms, p95 {p95:.1f}ms")
    print(f"\n{cautions(results)}")


if __name__ == "__main__":
    asyncio.run(main())
