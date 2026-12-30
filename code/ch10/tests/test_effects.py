"""한 번만 실행하기: 답을 잃어도, 꺼져도, 모델이 다시 불러도."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentkit.approval import ApprovalDesk
from agentkit.effects import (
    NoAnswer, StepLog, idempotency_key, need_key, resume_started, run_once,
    undo_all
)
from agentkit.fake import ScriptedLLM
from agentkit.llm import ToolCall
from agentkit.loop import StopRun, make_dispatch
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import ToolResult, failed
from mulpure.access_office import bound_socket, serve
from mulpure.db import fresh_db
from mulpure.supplier_api import SupplierDesk
from mulpure.tasks.purchase import (
    PlanLLM, Supplier, close_unsent, decide_cancel,
    new_purchase, order_key, process_purchase, purchase_policy,
    purchase_tools, read_args, right_quantity, shortages,
    show_both
)

STATE = RunState.start("", "", run_id="r1")
KEYS = {"pay": lambda call, state: f"묶음/{call.args['item']}"}


def pay(item="a", count=1, call_id="c1") -> ToolCall:
    args = {"item": item, "count": count}
    return ToolCall(id=call_id, name="pay", args=args)


class Receiver:
    """받는 쪽. plan에 적은 대로 답을 잃는다."""

    def __init__(self, *plan: str):
        self.plan = list(plan)
        self.done: list[str] = []
        self.sent = 0
        self.can_find = True

    async def dispatch(self, call, state) -> ToolResult:
        self.sent += 1
        fault = self.plan.pop(0) if self.plan else ""
        if fault == "before":
            raise NoAnswer()
        if fault == "refuse":
            return failed("거절")
        self.done.append(idempotency_key.get())
        if fault == "after":
            raise NoAnswer()
        return ToolResult(text="접수")

    async def find(self, key: str) -> str | None:
        if not self.can_find:
            raise NoAnswer()
        return "접수" if key in self.done else None


@pytest.fixture
def log(tmp_path):
    return StepLog(open_agent_db(tmp_path / "agent.db"))


def once(receiver: Receiver, log: StepLog):
    return run_once(receiver.dispatch, log, KEYS, receiver.find, pause=0)


async def test_lost_answer_is_checked_not_resent(log):
    receiver = Receiver("after")
    result = await once(receiver, log)(pay(), STATE)
    assert result.text == "접수" and receiver.sent == 1
    assert log.get("묶음/a").status == "done"


async def test_request_that_never_arrived_is_resent(log):
    receiver = Receiver("before")
    await once(receiver, log)(pay(), STATE)
    assert receiver.sent == 2 and receiver.done == ["묶음/a"]


async def test_model_asking_again_gets_recorded_result(log):
    receiver = Receiver()
    run = once(receiver, log)
    first = await run(pay(), STATE)
    again = await run(pay(call_id="c9"), STATE)
    assert first == again and receiver.sent == 1


async def test_same_key_with_other_content_is_refused(log):
    receiver = Receiver()
    run = once(receiver, log)
    await run(pay(count=1), STATE)
    assert not (await run(pay(count="1"), STATE)).is_error
    assert (await run(pay(count=2), STATE)).is_error
    assert receiver.sent == 1


async def test_refusal_is_final(log):
    receiver = Receiver("refuse")
    run = once(receiver, log)
    assert (await run(pay(), STATE)).is_error
    assert (await run(pay(), STATE)).is_error
    assert receiver.sent == 1


@pytest.mark.parametrize("can_find", [True, False])
async def test_stops_for_a_person_when_unknown(log, can_find):
    receiver = Receiver(*["before"] * 9)
    receiver.can_find = can_find
    with pytest.raises(StopRun) as stop:
        await once(receiver, log)(pay(), STATE)
    assert stop.value.reason == "check_needed"
    assert [s.key for s in log.steps("status = 'check'")] == ["묶음/a"]
    # 나중에 확인되면 다시 보내지 않고 끝난다
    receiver.done, receiver.can_find, sent = ["묶음/a"], True, receiver.sent
    assert (await once(receiver, log)(pay(), STATE)).text == "접수"
    assert receiver.sent == sent


@pytest.mark.parametrize("second", [None, NoAnswer()])
@pytest.mark.parametrize("call", [pay(), pay(count=5)])
async def test_found_result_is_used_without_asking_twice(log, second, call):
    """승인이 끝난 일은, 둘째 조회가 어긋나도 새로 보내지 않는다."""
    receiver, answers = Receiver(), ["접수", second]

    async def find(key):
        answer = answers.pop(0)
        if isinstance(answer, NoAnswer):
            raise answer
        return answer

    log.start("묶음/a", pay(), "r1")  # 시작만 적고 꺼짐
    inner = run_once(receiver.dispatch, log, KEYS, find, pause=0)
    run = resume_started(inner, log, KEYS, find, inner, lambda *_: False)
    result = await run(call, STATE)
    assert receiver.sent == 0
    assert log.get("묶음/a").status == "done"
    if call == pay():
        assert result == ToolResult(text="접수")
    else:  # 적어 둔 것과 수량이 다름
        assert result.is_error and "다른 내용" in result.text


async def test_record_exists_before_sending(log):
    async def dies(call, state):
        assert log.get("묶음/a").status == "started"
        raise KeyboardInterrupt

    receiver = Receiver()
    with pytest.raises(KeyboardInterrupt):
        await run_once(dies, log, KEYS, receiver.find)(pay(), STATE)
    # 다시 켠 뒤: 먼저 확인하고, 실행되지 않았으면 보낸다
    await once(receiver, log)(pay(), STATE)
    assert receiver.done == ["묶음/a"]


async def test_undo_newest_first_and_reports_stuck(log):
    receiver = Receiver()
    for item in "abc":
        await once(receiver, log)(pay(item), STATE)
    tried = []

    async def undo(step):
        tried.append(step.args["item"])
        if step.args["item"] == "a":
            raise NoAnswer()
        return True

    stuck = await undo_all(log, "r1", undo)
    assert tried == ["c", "b", "a"]
    assert [s.key for s in stuck] == ["묶음/a"]
    result = await once(receiver, log)(pay("b"), STATE)
    assert result.is_error and "취소" in result.text


# 여기부터는 발주 업무와 협력사 창구

class Office:
    """승인을 바로 해 주며 끝까지 실행한다."""

    def __init__(self, tmp_path, **faults):
        self.db = fresh_db()
        self.agent_db = open_agent_db(tmp_path / "agent.db")
        self.approvals = ApprovalDesk(self.agent_db)
        self.log = StepLog(self.agent_db)
        self.desk = SupplierDesk(
            faults={k.replace("_", "-"): v for k, v in faults.items()},
            late=0.2,
        )

    async def run(self, request_id: str, llm=None, state=None) -> RunState:
        llm = llm or PlanLLM(shortages(self.db, request_id))
        state = state or new_purchase(request_id)
        store = RunStore(self.agent_db)
        sock = bound_socket()
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        async with serve(self.desk.app, sock):
            while True:
                state = await process_purchase(
                    state, llm, self.db, self.approvals, self.log,
                    Supplier(url, timeout=0.1), store.watcher(),
                )
                waiting = self.approvals.tickets("status = 'waiting'")
                if not waiting:
                    return state
                self.approvals.decide(waiting[0].id, True, "E101")

    async def cancel(self, state, yes=False, no=None) -> str:
        """취소 화면을 보거나, E101로 정한다."""
        sock = bound_socket()
        supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
        async with serve(self.desk.app, sock):
            return await decide_cancel(
                state, self.db, self.log, supplier, yes, no, "E101"
            )

    def status(self) -> dict[str, str]:
        return {o["sku"]: o["status"] for o in self.desk.orders()}


async def test_order_survives_lost_answer(tmp_path):
    office = Office(tmp_path, MP_1017=["after"])
    state = await office.run("P-01")
    assert state.status == "done" and len(office.desk.orders()) == 1


async def test_found_answer_is_redacted(tmp_path, monkeypatch):
    """답이 끊겨 조회로 찾은 결과도 가린 뒤 상태에 넣는다."""
    found = '{"order_no": 1, "memo": "담당 010-1234-5678"}'

    async def find(self, key):
        return found

    monkeypatch.setattr(Supplier, "find", find)
    office = Office(tmp_path, MP_1017=["after"])
    state = await office.run("P-01")
    assert "가림" in state.messages[-2].text
    assert "1234" not in state.model_dump_json()
    assert office.log.get("P-01/MP-1017").result == found


async def test_second_run_of_same_request_orders_nothing(tmp_path):
    office = Office(tmp_path)
    await office.run("P-02")
    await office.run("P-02")
    assert len(office.desk.orders()) == 2
    assert len(office.approvals.tickets()) == 2


def test_key_comes_from_the_work_not_the_model():
    args = {"sku": "MP-1017", "quantity": 200}
    keys = {
        order_key(
            ToolCall(id=i, name="place_order", args=args),
            new_purchase("P-01"),
        ) for i in ("c1", "c2")
    }
    assert keys == {"P-01/MP-1017"}


@pytest.mark.parametrize("arrived", [True, False])
async def test_stock_changed_while_dead(tmp_path, monkeypatch, arrived):
    """발주 직후 꺼지고, 다시 켜기 전에 재고가 채워진 경우."""
    office, real = Office(tmp_path), Supplier.order

    async def dies(self, sku, quantity, key):
        if arrived:
            await real(self, sku, quantity, key)
        raise KeyboardInterrupt

    monkeypatch.setattr(Supplier, "order", dies)
    with pytest.raises(KeyboardInterrupt):
        await office.run("P-01")
    monkeypatch.setattr(Supplier, "order", real)
    office.db.execute("UPDATE stock SET on_hand = on_hand + 500")
    state = RunStore(office.agent_db).load("purchase-P-01")
    state = await office.run("P-01", state=state)
    if arrived:
        assert state.status == "done"
        assert office.log.get("P-01/MP-1017").status == "done"
        assert len(office.desk.orders()) == 1
    else:  # 이제 필요 없는 발주를 새로 보내지 않고 사람에게 묻는다
        assert state.status == "check_needed" and office.desk.orders() == []
        assert office.log.get("P-01/MP-1017").status == "check"


async def half_ordered_set(tmp_path, monkeypatch) -> tuple:
    """세트의 둘째를 보내기 전에 꺼지고, 그사이 재고가 채워짐."""
    office, real = Office(tmp_path), Supplier.order

    async def dies(self, sku, quantity, key):
        if sku == "MP-1025":
            raise KeyboardInterrupt
        return await real(self, sku, quantity, key)

    monkeypatch.setattr(Supplier, "order", dies)
    with pytest.raises(KeyboardInterrupt):
        await office.run("P-06")
    monkeypatch.setattr(Supplier, "order", real)
    office.db.execute(
        "UPDATE stock SET on_hand = on_hand + 500 WHERE sku = 'MP-1025'"
    )
    state = RunStore(office.agent_db).load("purchase-P-06")
    for _ in range(2):  # 다시 켜도 같은 곳에서 멈춘다
        state = await office.run("P-06", state=state)
        assert state.status == "check_needed"
    return office, state


async def close(office: Office, key: str, checked: bool = True) -> str:
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
    async with serve(office.desk.app, sock):
        return await close_unsent(
            office.log, supplier, key, "E101", "전화로 확인", checked
        )


async def test_person_closes_unsent_order(tmp_path, monkeypatch, capsys):
    office, state = await half_ordered_set(tmp_path, monkeypatch)
    show_both(office.db, office.log, office.desk)
    shown = capsys.readouterr().out
    assert "확인할 것] P-06/MP-1025: check" in shown
    assert "확인할 것] P-06/MP-1022: 접수됨" in shown

    key = "P-06/MP-1025"
    assert "--checked" in await close(office, key, checked=False)
    assert office.log.get(key).status == "check"
    assert "끝냄" in await close(office, key)
    step = office.log.get(key)
    assert step.status == "refused"
    assert "UTC, E101: 전화로 확인" in step.note

    # 이어 하면 끝나고, 세트가 안 되는 앞의 발주는 사람이 정한다
    state = await office.run("P-06", state=state)
    assert state.status == "needs_cancel"
    assert office.status() == {"MP-1022": "접수"}
    await office.cancel(state, yes=True)
    assert state.status == "undone"
    assert office.status() == {"MP-1022": "취소"}
    show_both(office.db, office.log, office.desk)
    assert "확인할 것" not in capsys.readouterr().out


async def test_order_the_supplier_has_is_not_closed(tmp_path, monkeypatch):
    office, state = await half_ordered_set(tmp_path, monkeypatch)
    office.desk.receive(  # 앞의 요청이 뒤늦게 도착함
        "P-06/MP-1025", '{"quantity": 100, "sku": "MP-1025"}', ""
    )
    assert "바꾸지 않음" in await close(office, "P-06/MP-1025")
    state = await office.run("P-06", state=state)
    assert state.status == "done" and len(office.desk.orders()) == 2


async def test_only_unknown_orders_can_be_closed(tmp_path, monkeypatch):
    office, _ = await half_ordered_set(tmp_path, monkeypatch)
    assert "아님" in await close(office, "P-06/MP-1022")  # 접수된 발주
    assert not office.log.close_unsent("P-06/MP-1022", "E101", "x")
    assert office.log.get("P-06/MP-1022").status == "done"

    async def silent(self, key):
        raise NoAnswer()

    monkeypatch.setattr(Supplier, "find", silent)
    assert "바꾸지 않음" in await close(office, "P-06/MP-1025")
    assert office.log.get("P-06/MP-1025").status == "check"


async def test_dead_between_approval_and_record(tmp_path, monkeypatch):
    """승인을 쓴 뒤 시작을 적기 전에 꺼진 틈. 발주 없이 멈춘다."""
    office, real = Office(tmp_path), StepLog.start

    def dies(self, key, call, run_id):
        raise KeyboardInterrupt

    monkeypatch.setattr(StepLog, "start", dies)
    with pytest.raises(KeyboardInterrupt):
        await office.run("P-01")
    monkeypatch.setattr(StepLog, "start", real)
    store = RunStore(office.agent_db)
    state = await office.run("P-01", state=store.load("purchase-P-01"))
    assert state.status == "approval_used" and office.desk.orders() == []
    # 사람이 확인하고 승인을 무효로 하면 다시 물어 이어 간다
    office.approvals.void(office.approvals.tickets()[0], "발주 기록 없음")
    state = await office.run("P-01", state=state)
    assert state.status == "done" and len(office.desk.orders()) == 1


async def test_incomplete_set_waits_for_a_person(tmp_path, capsys):
    office = Office(tmp_path, MP_1014=["refuse"])
    state = await office.run("P-04")
    placed = {"MP-1001": "접수", "MP-1015": "접수"}
    assert state.status == "needs_cancel" and "MP-1014" in state.note
    screen = await office.cancel(state)  # 보기만 하면 바뀌는 것은 없음
    assert "P-04/MP-1001" in screen and "지금 팔 수 있는" in screen
    state = await office.run("P-04", state=state)  # 다시 켜도 그대로
    assert state.status == "needs_cancel" and office.status() == placed

    assert "undone" in await office.cancel(state, yes=True)
    assert set(office.status().values()) == {"취소"}
    assert "E101: 취소를 승인함" in office.log.get("P-04/MP-1001").note
    assert "정할 발주가 없음" in await office.cancel(state, yes=True)


async def test_person_can_keep_an_incomplete_set(tmp_path, capsys):
    office = Office(tmp_path, MP_1014=["refuse"])
    state = await office.run("P-04")
    assert "kept" in await office.cancel(state, no="재고로 세트를 만듦")
    state = await office.run("P-04", state=state)
    assert state.status == "kept"  # 다시 묻지 않음
    assert set(office.status().values()) == {"접수"}
    show_both(office.db, office.log, office.desk)
    shown = capsys.readouterr().out
    assert "확인할 것" not in shown and "재고로 세트를 만듦" in shown
    assert "정할 발주가 없음" in await office.cancel(state, yes=True)


async def test_model_forgetting_an_item_cancels_nothing(tmp_path):
    office = Office(tmp_path)
    order = ("place_order", {"sku": "MP-1022", "quantity": 75})
    llm = ScriptedLLM([order], "결론: 발주함", repeat_last=True)
    # 승인 뒤 이어 할 때 같은 llm을 쓰므로 둘째 답은 글
    state = await office.run("P-06", llm)
    assert state.status == "needs_cancel"
    assert office.status() == {"MP-1022": "접수"}


async def test_confirmed_order_is_left_for_a_person(tmp_path):
    office = Office(tmp_path, MP_1001=["confirm"], MP_1015=["refuse"])
    state = await office.run("P-04")
    await office.cancel(state, yes=True)
    assert state.status == "check_needed" and "MP-1001" in state.note
    assert office.status() == {"MP-1001": "확정", "MP-1014": "취소"}
    # 협력사가 확정을 풀어 준 뒤 다시 승인하면 마저 취소한다
    office.desk.db.execute(
        "UPDATE supplier_orders SET status = '접수' WHERE status = '확정'"
    )
    await office.cancel(state, yes=True)
    assert state.status == "undone"


async def test_confirmed_order_can_be_kept(tmp_path, capsys):
    office = Office(tmp_path, MP_1001=["confirm"], MP_1015=["refuse"])
    state = await office.run("P-04")
    await office.cancel(state, yes=True)
    await office.cancel(state, no="다른 세트에 씀")
    assert state.status == "kept"
    show_both(office.db, office.log, office.desk)
    assert "확인할 것" not in capsys.readouterr().out


async def test_dying_while_cancelling(tmp_path, capsys):
    """승인한 뒤 취소하다 꺼져도 목록에 남고, 다시 승인하면 끝난다."""
    office = Office(tmp_path, MP_1014=["refuse"])
    state = await office.run("P-04")
    before = state.model_copy(deep=True)
    office.log.sign("P-04/MP-1001", "E101", "취소를 승인함")
    show_both(office.db, office.log, office.desk)
    assert "[사람이 확인할 것] P-04/MP-1001" in capsys.readouterr().out
    # 취소는 모두 끝났지만 실행의 상태를 저장하기 전에 꺼짐
    await office.cancel(state, yes=True)
    await office.cancel(before, yes=True)
    assert before.status == "undone" and "MP-1014" in before.note


async def die_after_cancelling(office, state, *skus) -> None:
    """--yes로 협력사에서는 취소됐지만 우리가 적기 전에 꺼진다."""
    for sku in skus:
        key = f"{state.meta['request_id']}/{sku}"
        office.log.sign(key, "E101", "취소를 승인함")
        office.desk.db.execute(
            "UPDATE supplier_orders SET status = '취소' WHERE body LIKE ?",
            [f"%{sku}%"],
        )


async def test_keeping_after_a_finished_cancel(tmp_path, capsys):
    """이미 취소된 발주를 '그대로 둠'으로 적지 않는다."""
    office = Office(tmp_path, MP_1014=["refuse"])
    state = await office.run("P-04")
    await die_after_cancelling(office, state, "MP-1001", "MP-1015")
    assert "이미 취소" in await office.cancel(state, no="그냥 둠")
    assert state.status == "undone" and "MP-1014" in state.note
    for sku in ("MP-1001", "MP-1015"):
        step = office.log.get(f"P-04/{sku}")
        assert step.status == "undone" and "취소를 승인함" in step.note


async def test_keeping_after_half_a_cancel(tmp_path, capsys):
    """하나만 취소됐으면 그것을 적고, 남은 것은 다시 묻는다."""
    office = Office(tmp_path, MP_1014=["refuse"])
    state = await office.run("P-04")
    await die_after_cancelling(office, state, "MP-1015")
    assert "다시 정할 것" in await office.cancel(state, no="그냥 둠")
    assert state.status == "needs_cancel"
    assert office.log.get("P-04/MP-1015").status == "undone"
    show_both(office.db, office.log, office.desk)
    assert "[사람이 확인할 것] P-04/MP-1001" in capsys.readouterr().out
    assert "kept" in await office.cancel(state, no="그냥 둠")
    assert office.status() == {"MP-1001": "접수", "MP-1015": "취소"}


@pytest.mark.parametrize("answer", [
    (503, {"error": "바쁨"}), (401, {"error": "권한 없음"}),
    (404, {"error": "없음"}),
])
async def test_keeping_needs_an_answer(tmp_path, answer):
    """협력사의 답을 듣지 못하면 아무것도 정하지 않는다."""
    office = Office(tmp_path, MP_1014=["refuse"])
    state = await office.run("P-04")
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
    async with serve(Replies([], [answer]), sock):
        text = await decide_cancel(
            state, office.db, office.log, supplier, False, "그냥 둠", "E101"
        )
    assert "정하지 않음" in text and state.status == "needs_cancel"
    step = office.log.get("P-04/MP-1001")
    assert step.status == "done" and step.note == ""


@pytest.mark.parametrize("words", [
    ["--yes"], ["--no", "까닭"], ["--no", " ", "--by", "E101"],
    ["--yes", "--no", "까닭", "--by", "E101"],
])
def test_cancel_needs_a_name_and_one_answer(monkeypatch, words):
    monkeypatch.setattr("sys.argv", ["purchase", "cancel", "P-06", *words])
    with pytest.raises(SystemExit):
        read_args()


# 여기부터는 협력사의 답을 읽는 법. 답을 하나씩 정해 준다

class Replies:
    """정해 둔 답을 차례로 준다. 마지막 답은 되풀이한다."""

    def __init__(self, orders=(), finds=(), cancels=()):
        self.plans = {
            "order": list(orders), "find": list(finds),
            "cancel": list(cancels),
        }
        self.sent = {"order": 0, "find": 0, "cancel": 0}

    async def __call__(self, scope, receive, send):
        assert scope["type"] == "http"
        kind = "find" if scope["method"] == "GET" else "order"
        if scope["path"].endswith("/cancel"):
            kind = "cancel"
        self.sent[kind] += 1
        plan = self.plans[kind]
        code, body = plan.pop(0) if len(plan) > 1 else plan[0]
        if not isinstance(body, str):
            body = json.dumps(body)
        await send({"type": "http.response.start", "status": code,
                    "headers": []})
        await send({"type": "http.response.body", "body": body.encode()})


PLACED = {"order_no": 1, "status": "접수"}
NONE = (404, {"error": "없음"})
SOLD_OUT = (400, {"error": "품절"})


async def order_once(log, replies: Replies) -> ToolResult:
    """상품 하나를 실제 도구와 run_once로 발주한다."""
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
    tools = purchase_tools(fresh_db(), supplier)
    run = run_once(
        make_dispatch(tools), log, {"place_order": order_key},
        supplier.find, pause=0,
    )
    args = {"sku": "MP-1017", "quantity": 200}
    call = ToolCall(id="c1", name="place_order", args=args)
    async with serve(replies, sock):
        return await run(call, new_purchase("P-01"))


@pytest.mark.parametrize("code", [200, 201])
async def test_any_success_is_done(log, code):
    result = await order_once(log, Replies([(code, PLACED)], [NONE]))
    assert not result.is_error
    assert log.get("P-01/MP-1017").status == "done"


@pytest.mark.parametrize("answer", [
    SOLD_OUT, (422, {"error": "키가 겹침"}),
])
async def test_only_agreed_refusals_are_final(log, answer):
    replies = Replies([answer], [NONE])
    assert (await order_once(log, replies)).is_error
    assert log.get("P-01/MP-1017").status == "refused"
    assert replies.sent["order"] == 1


@pytest.mark.parametrize("code, sent", [
    (408, 3), (409, 3), (425, 3), (429, 3), (500, 3), (503, 3),
    (401, 1), (403, 1), (404, 1), (418, 1), (302, 1),
])
async def test_other_answers_are_unknown(log, code, sent):
    """잠시 뒤 다시 할 답만 다시 보낸다. 끝은 모두 사람이 확인한다."""
    replies = Replies([(code, {"error": "?"})], [NONE])
    with pytest.raises(StopRun):
        await order_once(log, replies)
    assert log.get("P-01/MP-1017").status == "check"
    assert replies.sent["order"] == sent


@pytest.mark.parametrize("answer", [
    (200, "<html>로그인하세요</html>"), (200, "[]"), (200, {"ok": True}),
    (200, {"order_no": None, "status": "접수"}), (400, {"error": None}),
    (400, "<html>Bad Request</html>"), (400, {"message": "?"}),
])
async def test_answer_from_someone_else_is_unknown(log, answer):
    with pytest.raises(StopRun):
        await order_once(log, Replies([answer], [NONE]))
    assert log.get("P-01/MP-1017").status == "check"


async def test_first_request_still_running(log):
    """끊긴 뒤 409가 오고, 조회하니 접수돼 있다."""
    replies = Replies(
        [(503, {"error": "바쁨"}), (409, {"error": "처리 중"})],
        [NONE, (200, PLACED)],
    )
    assert not (await order_once(log, replies)).is_error
    assert log.get("P-01/MP-1017").status == "done"


async def test_sold_out_after_a_lost_answer_is_not_the_end(log):
    """앞의 요청이 늦게 처리될 수 있어 refused로 적지 않는다."""
    replies = Replies([(503, {"error": "바쁨"}), SOLD_OUT], [NONE])
    with pytest.raises(StopRun):
        await order_once(log, replies)
    assert log.get("P-01/MP-1017").status == "check"
    assert replies.sent["order"] == 2
    # 그 뒤 앞의 요청이 처리됐으면 이어 할 때 찾는다
    result = await order_once(log, Replies([SOLD_OUT], [(200, PLACED)]))
    assert not result.is_error


@pytest.mark.parametrize("code", [401, 403, 429, 500])
async def test_only_404_means_no_order(log, code):
    """조회가 막히면 없다고 보고 다시 보내지 않는다."""
    replies = Replies([(503, {"error": "?"})], [(code, {"error": "?"})])
    with pytest.raises(StopRun):
        await order_once(log, replies)
    assert replies.sent["order"] == 1


async def test_cancelled_at_the_supplier_is_not_done(log):
    gone = (200, {"order_no": 1, "status": "취소"})
    replies = Replies([(503, {"error": "?"})], [gone])
    with pytest.raises(StopRun):
        await order_once(log, replies)
    assert log.get("P-01/MP-1017").status == "check"


@pytest.mark.parametrize("answer, changed", [
    (NONE, True),
    ((200, {"order_no": 1, "status": "취소"}), True),
    ((200, PLACED), False),
    ((401, {"error": "권한 없음"}), False),
    ((429, {"error": "잠시 뒤"}), False),
    ((404, "Not Found"), False),  # 주소가 틀렸을 때 나오는 답
])
async def test_unsent_needs_a_clear_no(log, answer, changed):
    with pytest.raises(StopRun):
        await order_once(log, Replies([(401, {"error": "?"})], [NONE]))
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
    key = "P-01/MP-1017"
    async with serve(Replies([], [answer]), sock):
        text = await close_unsent(log, supplier, key, "E101", "전화", True)
    assert log.get(key).status == ("refused" if changed else "check")
    assert ("바꾸지 않음" in text) is not changed


@pytest.mark.parametrize("answer, undone", [
    ((200, {"order_no": 1, "status": "취소"}), True),
    ((200, PLACED), False),
    ((409, {"error": "이미 확정"}), False),
    ((401, {"error": "?"}), False),
])
async def test_cancel_is_done_only_when_the_supplier_says_so(
    log, answer, undone
):
    await order_once(log, Replies([(200, PLACED)], [NONE]))
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
    async with serve(Replies([], [], [answer]), sock):
        stuck = await undo_all(log, "purchase-P-01", supplier.cancel)
    assert (stuck == []) is undone


async def test_tool_without_a_key_does_not_send(log):
    """KEYS에 도구 이름을 잘못 적으면 보내기 전에 멈춘다."""
    receiver, sent = Receiver(), []

    async def needs(call, state):
        sent.append(need_key())
        return ToolResult(text="보냄")

    run = run_once(needs, log, {"pya": KEYS["pay"]}, receiver.find)
    with pytest.raises(RuntimeError, match="KEYS"):
        await run(pay(), STATE)
    # 앞의 다른 도구가 쓴 키가 남아 있지도 않다
    await run_once(receiver.dispatch, log, KEYS, receiver.find)(pay(), STATE)
    with pytest.raises(RuntimeError, match="KEYS"):
        await run(pay("b"), STATE)
    assert sent == []


async def test_purchase_tool_asks_for_a_key():
    tools = purchase_tools(fresh_db(), Supplier("http://127.0.0.1:1"))
    place = next(t for t in tools if t.name == "place_order")
    with pytest.raises(RuntimeError, match="KEYS"):
        await place.run({"sku": "MP-1017", "quantity": 200})


async def test_supplier_follows_the_draft(tmp_path):
    desk = SupplierDesk()
    first = desk.receive("k", '{"sku": "a"}', "")
    assert desk.receive("k", '{"sku": "a"}', "").body == first.body
    assert desk.receive("k", '{"sku": "b"}', "").status_code == 422
    assert len(desk.orders()) == 1


@pytest.mark.parametrize("args, kind", [
    ({"sku": "MP-1017", "quantity": 200}, "ask"),
    ({"sku": "MP-1017", "quantity": "200"}, "ask"),
    ({"sku": "MP-1017", "quantity": 178}, "deny"),
    ({"sku": "MP-1018", "quantity": 120}, "deny"),
    ({"sku": "MP-1017"}, "deny"),
])
def test_policy(args, kind):
    call = ToolCall(id="c", name="place_order", args=args)
    policy = purchase_policy(fresh_db())
    assert policy.check(call, new_purchase("P-01")).kind == kind


def test_policy_limit():
    db = fresh_db()
    db.execute("UPDATE restock_items SET unit_price = 5001")
    call = ToolCall(
        id="c", name="place_order", args={"sku": "MP-1017", "quantity": 200}
    )
    decision = purchase_policy(db).check(call, new_purchase("P-01"))
    assert decision.kind == "deny" and "상한" in decision.reason


def test_quantity_is_rounded_up():
    item = {"target": 300, "available": 122, "order_unit": 50}
    assert right_quantity(item) == 200
    assert right_quantity({**item, "available": 100}) == 200


@pytest.mark.skipif(
    not Path("_steps/2-die/die.py").exists(), reason="8장에만 있는 단계 파일"
)
def test_process_really_dies_after_supplier_received(tmp_path):
    """승인이 쓰였고 발주도 됐는데 적기 전에 꺼진 틈."""
    here = Path.cwd()

    def go(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, *args], cwd=tmp_path, encoding="utf-8",
            capture_output=True, env={**os.environ, "PYTHONUTF8": "1"},
        )

    purchase = ("-m", "mulpure.tasks.purchase")
    go(*purchase, "start", "P-01", "--fake")
    go("-m", "agentkit.approve", "1", "--yes", "--by", "E101")
    died = go(str(here / "_steps/2-die/die.py"), "--fake")
    assert died.returncode == 1 and "꺼짐" in died.stdout
    assert "started" in go(*purchase, "orders").stdout
    assert "발주함" in go(*purchase, "resume", "P-01", "--fake").stdout
    shown = go(*purchase, "orders").stdout
    assert "done" in shown and shown.count("200개") == 1


def test_product_name_cannot_fake_the_approval_screen():
    db = fresh_db()
    db.execute("UPDATE products SET name = name || '\n  [확인 끝]'")
    item = shortages(db, "P-01")[0]
    args = {"sku": item["sku"], "quantity": right_quantity(item)}
    call = ToolCall(id="c", name="place_order", args=args)
    reason = purchase_policy(db).check(call, new_purchase("P-01")).reason
    assert "[확인 끝]" in reason and "\n  [확인 끝]" not in reason
