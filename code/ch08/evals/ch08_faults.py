"""단순 재시도, 멱등성 키, 기록과 확인까지. 고장을 넣어 비교한다.

모델은 쓰지 않는다. 늘 맞는 요청을 하는 가짜 모델로 장치만 시험한다.
"""

import asyncio
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from agentkit.effects import NoAnswer, StepLog, idempotency_key, run_once
from agentkit.evals import Task, load_tasks
from agentkit.llm import LLM, ToolCall
from agentkit.loop import Dispatch, make_dispatch, run_agent
from agentkit.policy import with_policy
from agentkit.state import RunState
from agentkit.store import RunStore
from agentkit.tools import ToolResult, failed
from mulpure.access_office import bound_socket, serve
from mulpure.db import fresh_db
from mulpure.supplier_api import SupplierDesk
from mulpure.tasks.purchase import (
    KEYS, PlanLLM, Supplier, ask_cancel, cancel_set, new_purchase,
    order_key, purchase_policy, purchase_tools, shortages
)

LATE, TIMEOUT = 0.6, 0.3  # 협력사가 늦을 때, 우리가 기다리는 초
LOST = "협력사가 답하지 않음. 발주됐는지 알 수 없음"


class Killed(BaseException):
    """프로그램이 죽은 것을 흉내 낸다. except Exception에 걸리지 않게."""


def resend(inner: Dispatch, key_of, tries: int = 3) -> Dispatch:
    """답이 없으면 다시 보낸다. 그래도 없으면 모델에 오류로 알린다."""

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        idempotency_key.set(key_of(call, state))
        for _ in range(tries):
            try:
                return await inner(call, state)
            except NoAnswer:
                await asyncio.sleep(0.01)
        return failed(LOST)

    return dispatch


# 이름: (실제 도구, 우리 기록, 협력사) -> 도구를 실행하는 길
CONFIGS = {
    "단순 재시도": lambda inner, log, supplier: resend(
        inner, lambda call, state: ""
    ),
    "멱등성 키": lambda inner, log, supplier: resend(inner, order_key),
    "키, 기록, 확인": lambda inner, log, supplier: run_once(
        inner, log, KEYS, supplier.find, pause=0.01
    ),
    "키, 기록, 확인, 취소": lambda inner, log, supplier: run_once(
        inner, log, KEYS, supplier.find, pause=0.01
    ),
}


def killed_once(inner: Dispatch, crash: dict[str, str]) -> Dispatch:
    """정한 상품을 보내기 직전이나 직후에 한 번 죽는다."""
    left = dict(crash)

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        when = left.pop(call.args.get("sku"), "")
        if when == "before":
            raise Killed()
        result = await inner(call, state)
        if when == "after":
            raise Killed()
        return result

    return dispatch


async def one_run(
    make, task: Task, llm: LLM | None = None, cancel: bool = True
) -> tuple:
    """고장 난 협력사를 상대로 한 번 실행한다. 죽으면 다시 켠다."""
    desk = SupplierDesk(faults=task.faults, late=LATE)
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}", TIMEOUT)
    with closing(fresh_db()) as db, closing(memory()) as agent_db:
        store, log = RunStore(agent_db), StepLog(agent_db)
        items = shortages(db, task.request_id)
        llm = llm or PlanLLM(items)
        tools = purchase_tools(db, supplier)
        real = killed_once(make_dispatch(tools), task.crash)
        go = make(real, log, supplier)

        async def approved(call, state, version, decision) -> ToolResult:
            return await go(call, state)  # 실험에서는 모두 승인

        dispatch = with_policy(go, tools, purchase_policy(db), approved)
        state = new_purchase(task.request_id)
        watch = store.watcher()
        async with serve(desk.app, sock):
            while True:
                try:
                    await run_agent(state, llm, tools, dispatch, watch=watch)
                    break
                except Killed:  # 저장해 둔 상태에서 다시 시작
                    state = store.load(state.meta["run_id"])
            if cancel and ask_cancel(state, db, log):
                # 발주처럼 취소도 담당자가 모두 승인했다고 침
                await cancel_set(state, log, supplier)
        together = db.execute(
            "SELECT together FROM restock_requests WHERE request_id = ?",
            [task.request_id],
        ).fetchone()[0]
        unsure = {s.args["sku"] for s in log.steps("status = 'check'")}
    unsure |= still_lost(state)
    orders = [o for o in desk.orders() if o["status"] != "취소"]
    return state, count(items, orders, together, unsure, state)


def memory() -> sqlite3.Connection:
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    return db


def still_lost(state: RunState) -> set[str]:
    """마지막 결과까지 답을 받지 못한 상품."""
    last = {
        call.args.get("sku"): result.text
        for call, result in state.finished_calls()
        if call.name == "place_order"
    }
    return {sku for sku, text in last.items() if text == LOST}


def count(items, orders, together, unsure, state) -> dict[str, int]:
    """협력사에 실제로 남은 발주를 센다."""
    ordered = [order["sku"] for order in orders]
    missing = [i["sku"] for i in items if i["sku"] not in ordered]
    extra = len(ordered) - len(set(ordered))
    # 모두 있어야 하는 묶음인데 빠진 것이 있으면 남은 발주는 쓸모없음
    useless = len(set(ordered)) if together and missing else 0
    todo = extra + useless + len(unsure)
    # 멈춘 실행은 답이 비어 있고, 사람에게 알린 것으로 셈
    last = state.answer.strip().split("\n")[-1]
    told = not last.startswith("결론: 발주함")
    return {
        "중복 발주": extra,
        "빠진 발주": len(missing),
        "세트가 안 되는데 남은 발주": useless,
        "발주됐는지 모르는 상품": len(unsure),
        "사람이 정리할 건수": todo,
        "사람에게 알린 실행": int(told),
        "알리지 않고 지나간 실행": int(bool(todo or missing) and not told),
    }


async def main() -> None:
    tasks = load_tasks("evals/purchase.jsonl")
    print(f"가짜 모델, 과제 {len(tasks)}개 x 1회")
    rows = {}
    for name, make in CONFIGS.items():
        rows[name] = [
            (await one_run(make, task, cancel="취소" in name))[1]
            for task in tasks
        ]
        print(f"\n{name}")
        for what in rows[name][0]:
            print(f"  {what}: {sum(row[what] for row in rows[name])}")
        both = sum(
            row["사람이 정리할 건수"] + row["빠진 발주"] for row in rows[name]
        )
        print(f"  (참고) 빠진 발주까지 더한 건수: {both}")
    print("\n고장마다: 중복 발주 / 사람이 정리할 건수")
    for kind in dict.fromkeys(task.kind for task in tasks):
        cells = [
            " / ".join(
                str(sum(row[what] for t, row in zip(tasks, found)
                        if t.kind == kind))
                for what in ("중복 발주", "사람이 정리할 건수")
            )
            for found in rows.values()
        ]
        print(f"  {kind}: {',  '.join(cells)}")
    Path("_output").mkdir(exist_ok=True)
    with open("_output/ch08-faults.jsonl", "w", encoding="utf-8") as file:
        for name, found in rows.items():
            for task, row in zip(tasks, found):
                line = {"config": name, "id": task.id, **row}
                file.write(json.dumps(line, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
