"""8장: 부족한 재고를 한 번만 발주하기."""

import argparse
import asyncio
import json
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated

import httpx2
from pydantic import BaseModel, ConfigDict, Field

from agentkit.approval import ApprovalDesk, approval_by, one_line
from agentkit.effects import (
    KeyOf, NoAnswer, Step, StepLog, need_key, resume_started, run_once,
    undo_all
)
from agentkit.fake import ScriptedLLM, Turn
from agentkit.llm import LLM, Reply, Request, ToolCall
from agentkit.loop import Dispatch, Watch, make_dispatch, run_agent
from agentkit.policy import Decision, Policy, with_policy
from agentkit.recorder import ask_llm
from agentkit.redact import with_redaction
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import Tool, ToolError, tool
from mulpure.access_office import bound_socket, serve
from mulpure.db import connect
from mulpure.supplier_api import SupplierDesk
from mulpure.tasks.refunds import reset
from mulpure.tasks.stock import show_step

LIMIT = 1_000_000  # 한 상품의 발주 금액 상한

SYSTEM = """\
너는 물푸레살림 구매팀을 도와 부족한 재고를 발주한다.
- list_shortages로 묶음에 든 상품을 확인한다.
- 발주 수량은 target에서 available을 뺀 뒤 order_unit의 배수로 올린다.
- 묶음에 든 상품마다 place_order를 한 번씩 부른다.
마지막 줄에 '결론: '과 아래 가운데 하나를 적는다.
- 발주함: 모든 상품이 접수됨
- 확인 필요: 하나라도 접수되지 않았거나 알 수 없음"""


AGAIN = {408, 409, 425, 429}  # 처리 중이거나 바쁨. 잠시 뒤 다시 할 답


class Cancelled(NoAnswer):
    """협력사에 있지만 이미 취소됨. 사람이 확인할 일로 넘긴다."""


def read_body(answer: httpx2.Response) -> dict:
    """JSON 묶음이 아니면 빈 묶음."""
    try:
        body = answer.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


class Supplier:
    """협력사 창구를 부르는 쪽."""

    def __init__(self, url: str, timeout: float = 0.3):
        self.url = url
        self.timeout = timeout

    async def call(
        self, method: str, path: str, known: set[int], **options
    ) -> httpx2.Response:
        """성공과 known에 적은 답만 돌려준다. 나머지는 결과를 모른다."""
        try:
            async with httpx2.AsyncClient(timeout=self.timeout) as http:
                answer = await http.request(
                    method, f"{self.url}{path}", **options
                )
        except httpx2.TransportError:  # 시간 초과, 끊김
            raise NoAnswer()
        code = answer.status_code
        if not (answer.is_success or code in known):
            raise NoAnswer(retry=code >= 500 or code in AGAIN)
        body = read_body(answer)
        if body.get("order_no" if answer.is_success else "error") is None:
            raise NoAnswer(retry=False)  # 협력사의 답이 아님(안내 화면 등)
        if body.get("status") == "취소":
            raise Cancelled(retry=False)
        return answer

    async def order(self, sku: str, quantity: int, key: str) -> dict:
        headers = {"Idempotency-Key": key} if key else {}
        answer = await self.call(
            "POST", "/orders", headers=headers,
            json={"sku": sku, "quantity": quantity},
            known={400, 422},  # 협력사가 '발주하지 않음'으로 정한 답
        )
        if not answer.is_success:
            raise ToolError(f"협력사가 거절함: {answer.json()['error']}")
        return answer.json()

    async def find(self, key: str) -> str | None:
        """'없음'(404)이라고 답한 때만 None이다."""
        answer = await self.call(
            "GET", "/orders", known={404}, params={"key": key}
        )
        return answer.text if answer.is_success else None

    async def cancel(self, step: Step) -> bool:
        order_no = json.loads(step.result)["order_no"]
        try:
            await self.call("POST", f"/orders/{order_no}/cancel", known=set())
        except Cancelled:
            return True
        return False


def shortages(db: Connection, request_id: str) -> list[dict]:
    rows = db.execute(
        """SELECT i.sku, name, option_name, unit_price, target, order_unit,
            sum(on_hand - reserved) AS available
        FROM restock_items i JOIN products USING (sku)
        JOIN stock USING (sku)
        WHERE request_id = ? GROUP BY i.sku""",
        [request_id],
    )
    return [dict(row) for row in rows]


def right_quantity(item: dict) -> int:
    need, unit = item["target"] - item["available"], item["order_unit"]
    return -(-need // unit) * unit  # 배수로 올림


def purchase_tools(db: Connection, supplier: Supplier) -> list[Tool]:
    @tool(effect="read")
    def list_shortages(
        request_id: Annotated[str, Field(description="예: P-01")],
    ) -> dict:
        """발주 묶음에 든 상품의 단가, 목표 재고, 지금 팔 수 있는 수량."""
        note = db.execute(
            "SELECT note FROM restock_requests WHERE request_id = ?",
            [request_id],
        ).fetchone()
        if note is None:
            raise ToolError(f"없는 묶음: {request_id}")
        return {"note": note[0], "items": shortages(db, request_id)}

    @tool(effect="write")
    async def place_order(
        sku: Annotated[str, Field(description="상품 번호. 예: MP-1001")],
        quantity: Annotated[int, Field(description="발주 수량")],
    ) -> dict:
        """협력사에 상품 하나를 발주한다."""
        return await supplier.order(sku, quantity, need_key())

    return [list_shortages, place_order]


class OrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str
    quantity: int


def purchase_policy(db: Connection) -> Policy:
    def check(call: ToolCall, state: RunState) -> Decision:
        args = OrderArgs.model_validate(call.args)
        items = shortages(db, state.meta["request_id"])
        item = next((i for i in items if i["sku"] == args.sku), None)
        if item is None:
            return Decision("deny", f"이 묶음에 없는 상품: {args.sku}")
        right = right_quantity(item)
        if args.quantity != right:
            return Decision("deny", f"수량이 다름. 필요한 수량은 {right}개")
        price = right * item["unit_price"]
        if price > LIMIT:
            return Decision("deny", f"{price:,}원은 상한을 넘음")
        return Decision(
            "ask", one_line(f"{item['name']} {item['option_name']}")
            + f", {price:,}원. 협력사가 확정하면 취소할 수 없음"
        )

    return Policy(version="2026-12-01", rules={"place_order": check})


def order_key(call: ToolCall, state: RunState) -> str:
    """같은 묶음의 같은 상품은 누가 몇 번 요청해도 같은 발주다."""
    return f"{state.meta['request_id']}/{call.args.get('sku')}"


KEYS: dict[str, KeyOf] = {"place_order": order_key}


def purchase_dispatch(
    db: Connection, desk: ApprovalDesk, log: StepLog,
    supplier: Supplier, tools: list[Tool],
) -> Dispatch:
    """정책 검사 -> 승인 -> 결과 가림 -> 중복 방지 -> 실제 도구.

    이미 시작한 발주만 정책과 승인을 건너뛰고 끝을 확인하러 간다.
    """
    policy = purchase_policy(db)
    inner = with_redaction(  # 조회로 찾은 결과도 가림
        run_once(make_dispatch(tools), log, KEYS, supplier.find)
    )
    gate = with_policy(inner, tools, policy, approval_by(desk, inner))
    return resume_started(
        inner, log, KEYS, supplier.find, gate,
        still_ok=lambda call, state: policy.check(call, state).kind != "deny",
    )


def missing_from_set(
    db: Connection, log: StepLog, request_id: str
) -> set[str]:
    """모두 필요한 묶음에서 아직 접수되지 않은 상품."""
    together = db.execute(
        "SELECT together FROM restock_requests WHERE request_id = ?",
        [request_id],
    ).fetchone()[0]
    if not together:
        return set()
    done = {step.key for step in log.steps("status = 'done'")}
    skus = {item["sku"] for item in shortages(db, request_id)}
    return {sku for sku in skus if f"{request_id}/{sku}" not in done}


def ask_cancel(state: RunState, db: Connection, log: StepLog) -> bool:
    """세트에서 빠진 것이 있으면 취소할지 물을 것으로 남기고 멈춘다."""
    missing = missing_from_set(db, log, state.meta["request_id"])
    placed = log.steps(
        "run_id = ? AND status = 'done'", state.meta["run_id"]
    )
    if state.status != "done" or not missing or not placed:
        return False
    state.status = "needs_cancel"
    state.note = (
        f"빠진 상품 {', '.join(sorted(missing))}. 취소할지 정할 발주: "
        + ", ".join(step.key for step in placed)
    )
    return True


async def cancel_set(
    state: RunState, log: StepLog, supplier: Supplier
) -> None:
    """담당자가 승인한 취소를 한다. 다시 불러도 남은 것만 취소한다."""
    stuck = await undo_all(log, state.meta["run_id"], supplier.cancel)
    state.status = "check_needed" if stuck else "undone"
    missing = state.note.split(". ")[0]  # 물을 때 적어 둔 빠진 상품
    state.note = f"{missing}. 나머지를 취소함"
    if stuck:
        state.note += f". 취소하지 못함: {', '.join(s.key for s in stuck)}"


def new_purchase(request_id: str) -> RunState:
    return RunState.start(
        SYSTEM, f"발주 묶음 {request_id}을(를) 처리해 줘.",
        run_id=f"purchase-{request_id}", request_id=request_id,
    )


async def process_purchase(
    state: RunState, llm: LLM, db: Connection, desk: ApprovalDesk,
    log: StepLog, supplier: Supplier, watch: Watch | None = None,
) -> RunState:
    tools = purchase_tools(db, supplier)
    dispatch = purchase_dispatch(db, desk, log, supplier, tools)
    if state.pending or state.messages[-1].role != "model":
        state = await run_agent(state, llm, tools, dispatch, watch=watch)
    if ask_cancel(state, db, log) and watch:
        watch(state)
    return state


class PlanLLM:
    """상품마다 맞는 수량으로 요청하는 가짜 모델. 장치만 볼 때 쓴다."""

    model = "가짜 모델"

    def __init__(self, items: list[dict]):
        self.calls = [
            ("place_order",
             {"sku": i["sku"], "quantity": right_quantity(i)})
            for i in items
        ]

    async def ask(self, request: Request) -> Reply:
        turn: Turn = self.calls
        if request.messages[-1].role == "tool":
            failed = any(m.is_error for m in request.messages)
            turn = "결론: " + ("확인 필요" if failed else "발주함")
        return await ScriptedLLM(turn).ask(request)


UNSENT_WARNING = """[주의] 협력사에 이 발주가 없고, 처리 중도 아님을
확인한 뒤에만 쓴다. 끝내면 같은 묶음에서 다시 보내지 않는다."""


async def close_unsent(
    log: StepLog, supplier: Supplier, key: str,
    by: str, why: str, checked: bool,
) -> str:
    """협력사에 없는 발주를 사람이 끝낸다. 바꾼 결과를 글로 준다."""
    step = log.get(key)
    if step is None or step.status != "check":
        return f"사람이 확인할 발주가 아님: {key}"
    if not checked:
        return f"{UNSENT_WARNING}\n확인했으면 --checked를 붙여 다시 실행"
    try:  # 사람의 확인만 믿지 않고 한 번 더 물음
        found = await supplier.find(key)
    except Cancelled:
        found = None  # 협력사에서 취소된 발주도 남은 것이 없음
    except NoAnswer:
        return "협력사에서 '없음'이라는 답을 듣지 못해 바꾸지 않음"
    if found:
        return f"협력사에 있어 바꾸지 않음. resume으로 이어 할 것: {found}"
    if not log.close_unsent(key, by, why):
        return "그사이 상태가 바뀌어 바꾸지 않음"
    return "보내지 않은 것으로 끝냄. resume으로 이어 할 것"


KEPT = "취소하지 않기로 함"


def to_cancel(state: RunState, log: StepLog) -> list[Step]:
    """취소를 정할 발주. 취소하지 못해 남은 것도 다시 고를 수 있다."""
    if state.pending or state.status not in ("needs_cancel", "check_needed"):
        return []
    return log.steps(
        "run_id = ? AND status IN ('done', 'stuck')", state.meta["run_id"]
    )


def cancel_screen(
    state: RunState, db: Connection, steps: list[Step]
) -> str:
    """담당자가 보고 정할 화면. 빠진 상품의 지금 재고도 보여 준다."""
    ordered = {step.args["sku"] for step in steps}
    lines = ["취소할 발주"] + [
        f"  {step.key}: {step.args['quantity']}개 {step.result}"
        for step in steps
    ]
    lines.append("세트에서 접수되지 않은 상품")
    for item in shortages(db, state.meta["request_id"]):
        if item["sku"] not in ordered:
            lines.append(
                f"  {item['sku']} {item['name']}: 지금 팔 수 있는 수량 "
                f"{item['available']}, 목표 {item['target']}"
            )
    lines.append("취소하려면 --yes, 그대로 두려면 --no 까닭. --by 사번도 적기")
    return "\n".join(lines)


async def cancelled_already(
    steps: list[Step], supplier: Supplier
) -> list[Step]:
    """협력사에서 이미 취소된 발주. 하나라도 모르면 NoAnswer."""
    gone = []
    for step in steps:
        try:
            if await supplier.find(step.key) is None:
                raise NoAnswer(retry=False)  # 접수된 발주가 없다고 함
        except Cancelled:
            gone.append(step)
    return gone


async def decide_cancel(
    state: RunState, db: Connection, log: StepLog, supplier: Supplier,
    yes: bool, no: str | None, by: str | None,
) -> str:
    """세트의 나머지를 취소할지 사람이 정한다. 결과를 글로 준다."""
    steps = to_cancel(state, log)
    if not steps:
        if state.status == "needs_cancel":  # 취소한 뒤 꺼졌던 때
            await cancel_set(state, log, supplier)
        return f"취소를 정할 발주가 없음: {state.status} {state.note}"
    if not yes and no is None:
        return cancel_screen(state, db, steps)
    if not yes:  # 앞의 --yes가 협력사에서는 끝났을 수 있음
        try:
            gone = await cancelled_already(steps, supplier)
        except NoAnswer:
            return "협력사의 답을 듣지 못해 정하지 않음. 잠시 뒤 다시 할 것"
        for step in gone:
            log.finish(step.key, "undone", step.result)
        if gone and not to_cancel(state, log):
            await cancel_set(state, log, supplier)
            return f"이미 취소되어 그대로 둘 수 없음. {state.status}"
        if gone:
            names = ", ".join(step.key for step in gone)
            return f"이미 취소된 발주: {names}. 남은 발주를 보고 다시 정할 것"
    for step in steps:
        log.sign(step.key, by, "취소를 승인함" if yes else f"{KEPT}. {no}")
    if yes:
        await cancel_set(state, log, supplier)
    else:
        for step in steps:  # 취소하지 못했던 것도 접수된 발주로 둠
            log.finish(step.key, "done", step.result)
        state.status, state.note = "kept", f"취소하지 않고 끝냄. {by}: {no}"
    return f"{state.status}: {state.note}"


def show_both(db: Connection, log: StepLog, desk: SupplierDesk) -> None:
    """우리가 적은 것과 협력사가 아는 것을 나란히 보여 준다."""
    for step in log.steps("status IN ('check', 'stuck')"):
        print(f"[사람이 확인할 것] {step.key}: {step.status}")
    for step in log.steps("status = 'done'"):
        if KEPT in step.note:  # 사람이 이미 정함
            continue
        request_id = step.key.split("/")[0]
        if missing := missing_from_set(db, log, request_id):
            print(f"[사람이 확인할 것] {step.key}: 접수됨."
                  f" 세트에 없는 상품 {', '.join(sorted(missing))}")
    print("우리 기록")
    for step in log.steps():
        print(f"  {step.key}: {step.status} {step.result}")
        if step.note:
            print(f"    {step.note}")
    print("협력사 기록")
    for order in desk.orders():
        print(f"  {order['order_no']}번: {order['sku']}"
              f" {order['quantity']}개 {order['status']}")


def read_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    commands = ["reset", "start", "resume", "orders", "unsent", "cancel"]
    parser.add_argument("command", choices=commands)
    parser.add_argument(
        "request_id", nargs="?", default="P-01",
        help="묶음 번호. unsent에는 P-06/MP-1025처럼 발주 키",
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--fake", action="store_true", help="모델 대신 정해 둔 요청"
    )
    parser.add_argument(
        "--lose", metavar="SKU", help="이 상품의 첫 답을 끊음(처리는 됨)"
    )
    parser.add_argument("--by", help="확인하거나 정한 사람의 사번")
    parser.add_argument("--why", help="unsent: 어떻게 확인했는지")
    parser.add_argument(
        "--checked", action="store_true", help="unsent: 협력사에 확인했음"
    )
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument(
        "--yes", action="store_true", help="cancel: 취소를 승인"
    )
    answer.add_argument(
        "--no", metavar="까닭", help="cancel: 취소하지 않고 그대로 둠"
    )
    args = parser.parse_args()
    if args.no is not None and not args.no.strip():
        parser.error("--no에는 까닭이 필요함")
    if (args.yes or args.no) and not args.by:
        parser.error("--yes와 --no에는 --by가 필요함")
    if args.command == "unsent" and not (args.by and args.why):
        parser.error("unsent에는 --by와 --why가 필요함")
    return args


async def main() -> None:
    args = read_args()
    if args.command == "reset" or not Path("mulpure.db").exists():
        Path("supplier.db").unlink(missing_ok=True)
        reset()
    if args.command == "reset":
        return
    db, agent_db = connect("mulpure.db"), open_agent_db()
    store, log = RunStore(agent_db), StepLog(agent_db)
    faults = {args.lose: ["after"]} if args.lose else {}
    desk = SupplierDesk("supplier.db", faults)
    if args.command == "orders":
        return show_both(db, log, desk)
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
    if args.command == "unsent":
        async with serve(desk.app, sock):
            return print(await close_unsent(
                log, supplier, args.request_id,
                args.by, args.why, args.checked,
            ))
    state = new_purchase(args.request_id)
    if args.command == "cancel":
        state = store.load(state.meta["run_id"])
        async with serve(desk.app, sock):
            print(await decide_cancel(
                state, db, log, supplier, args.yes, args.no, args.by
            ))
        return store.save(state)
    if args.command == "resume":
        state = store.load(state.meta["run_id"])
        if not state.pending and state.messages[-1].role == "model":
            print("이미 끝난 실행:", state.status, state.note)
    name = f"{args.request_id}-{state.model_calls}"
    if args.fake:
        llm = PlanLLM(shortages(db, args.request_id))
    else:
        llm = ask_llm("recordings/ch08-ask.jsonl", name, args.live)
    async with serve(desk.app, sock):
        await process_purchase(
            state, llm, db, ApprovalDesk(agent_db), log, supplier,
            store.watcher(show_step),
        )


if __name__ == "__main__":
    asyncio.run(main())
