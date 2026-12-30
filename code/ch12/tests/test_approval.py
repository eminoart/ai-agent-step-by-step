"""승인: 인자·정책 판·기한에 묶이고, 한 번만 쓰이고, 꺼졌다 켜도 이어진다."""

import asyncio
import sys
from datetime import timedelta, timezone

import pytest
from pydantic import ValidationError

from agentkit.approval import ApprovalDesk, approval_by, utc_now
from agentkit.approve import main as approve_command
from agentkit.approve import screen
from agentkit.fake import ScriptedLLM
from agentkit.llm import ToolCall
from agentkit.loop import StopRun
from agentkit.policy import Decision
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import ToolResult
from mulpure.db import connect, fresh_db
from mulpure.tasks.refunds import (
    new_refund, process_refund, refund_tools
)

ASK = Decision("ask", "시험")
GOOD = {
    "request_id": "R-02", "quantity": 4, "reason": "변심", "amount": 30_000
}


class Clock:
    def __init__(self):
        self.time = utc_now()

    def __call__(self):
        return self.time


@pytest.fixture
def office():
    """승인 창구, 시계, 실행된 요청 목록, 승인 경로."""
    clock, done = Clock(), []
    desk = ApprovalDesk(open_agent_db(":memory:"), now=clock)

    async def inner(call, state):
        done.append(call.args)
        return ToolResult(text="됨")

    return desk, clock, done, approval_by(desk, inner)


async def go(approve, args=GOOD, version="1", call_id="c1", ask=ASK):
    call = ToolCall(id=call_id, name="refund", args=args)
    state = RunState.start("", "", run_id="r")
    return await approve(call, state, version, ask)


async def ask_and_approve(office):
    desk, _, _, approve = office
    with pytest.raises(StopRun, match="needs_approval"):
        await go(approve)
    assert desk.decide(1, approved=True, by="E103")


async def test_approved_call_runs_once(office):
    await ask_and_approve(office)
    *_, done, approve = office
    assert (await go(approve)).text == "됨"
    with pytest.raises(StopRun, match="approval_used"):
        await go(approve)
    assert done == [GOOD]


@pytest.mark.parametrize("change", [
    {"args": {**GOOD, "amount": 300_000}},
    {"args": {**GOOD, "request_id": "R-04"}},
    {"version": "2"},
    {"ask": Decision("ask", "근거가 바뀜")},
])
async def test_change_after_approval_voids_it(office, change):
    await ask_and_approve(office)
    desk, _, done, approve = office
    with pytest.raises(StopRun, match="승인 요청 2번"):
        await go(approve, **change)
    assert done == []
    assert [t.status for t in desk.tickets()] == ["void", "waiting"]
    # 원래 인자로 되돌려도 무효가 된 승인은 살아나지 않음
    with pytest.raises(StopRun, match="승인 요청 3번"):
        await go(approve)


async def test_expired_approval_is_asked_again(office):
    await ask_and_approve(office)
    desk, clock, done, approve = office
    clock.time += timedelta(hours=4)
    with pytest.raises(StopRun, match="승인 요청 2번"):
        await go(approve)
    clock.time += timedelta(hours=4)
    assert not desk.decide(2, approved=True, by="E103")
    assert done == []


def write_deadline(desk, clock, form):
    """남은 시간은 1분 그대로 두고 적는 모양만 바꾼다."""
    end = clock.time + timedelta(minutes=1)
    if form == "시간대 없음":
        text = end.replace(tzinfo=None).isoformat()
    else:
        zone = timezone(timedelta(hours=int(form)))
        text = end.astimezone(zone).isoformat()
    desk.db.execute("UPDATE approvals SET expires_at = ?", [text])


@pytest.mark.parametrize("form", ["9", "0", "-5"])
async def test_deadline_is_the_same_moment_in_any_zone(office, form):
    """글자로 견주면 +9는 지나도 살아 있고 -5는 남아도 끝난다."""
    desk, clock, done, approve = office
    await ask_and_approve(office)
    write_deadline(desk, clock, form)
    clock.time += timedelta(minutes=1)  # 정확히 끝나는 때부터 쓸 수 없음
    assert not desk.use(desk.tickets()[0])
    clock.time -= timedelta(microseconds=1)
    assert (await go(approve)).text == "됨"
    assert done == [GOOD]


@pytest.mark.parametrize("form", ["9", "0", "-5"])
async def test_answer_is_refused_from_the_deadline(office, form):
    desk, clock, _, approve = office
    with pytest.raises(StopRun):
        await go(approve)
    write_deadline(desk, clock, form)
    clock.time += timedelta(minutes=1)
    assert not desk.decide(1, approved=True, by="E103")
    clock.time -= timedelta(microseconds=1)
    assert desk.decide(1, approved=True, by="E103")


async def test_deadline_without_a_zone_is_refused(office):
    """어느 나라의 시각인지 모르면 읽지 않는다. 승인도 실행도 하지 않는다."""
    desk, clock, done, approve = office
    await ask_and_approve(office)
    ticket = desk.tickets()[0]
    write_deadline(desk, clock, "시간대 없음")
    for act in (lambda: desk.decide(1, True, "E103"),
                lambda: desk.use(ticket)):
        with pytest.raises(ValidationError, match="timezone"):
            act()
    with pytest.raises(ValidationError, match="timezone"):
        await go(approve)
    assert done == []


async def test_approval_does_not_cover_another_call(office):
    await ask_and_approve(office)
    *_, done, approve = office
    with pytest.raises(StopRun, match="needs_approval"):
        await go(approve, call_id="c2")
    assert done == []


async def test_denied_call_goes_back_to_model(office):
    desk, _, done, approve = office
    with pytest.raises(StopRun):
        await go(approve)
    desk.decide(1, approved=False, by="E103", note="두 묶음만")
    result = await go(approve)
    assert result.is_error and "두 묶음만" in result.text
    assert not desk.decide(1, approved=True, by="E103")
    assert done == []


def test_only_one_process_can_use_it(tmp_path):
    path = tmp_path / "agent.db"
    first = ApprovalDesk(open_agent_db(path))
    second = ApprovalDesk(open_agent_db(path))
    call = ToolCall(id="c1", name="refund", args=GOOD)
    number = first.ask(call, "r", "1", "시험")
    first.decide(number, approved=True, by="E103")
    ticket, same = first.latest("r", "c1"), second.latest("r", "c1")
    assert ticket == same
    assert [first.use(ticket), second.use(same)] == [True, False]


def refund_llm():
    return ScriptedLLM([("refund", GOOD)], "결론: 환불함")


def refunded(db) -> list:
    rows = db.execute("SELECT amount FROM refunds WHERE request_id = 'R-02'")
    return [row[0] for row in rows]


async def test_restart_continues_from_saved_state(tmp_path):
    """연결과 객체를 모두 버리고 파일만으로 이어 간다."""
    agent_path, shop_path = tmp_path / "agent.db", tmp_path / "shop.db"
    fresh_db(shop_path).close()

    def open_all():
        agent_db = open_agent_db(agent_path)
        return (
            RunStore(agent_db), ApprovalDesk(agent_db), connect(shop_path)
        )

    store, desk, db = open_all()
    state = await process_refund(
        new_refund("R-02"), refund_llm(), db, desk, store.watcher()
    )
    assert state.status == "needs_approval" and refunded(db) == []

    store, desk, db = open_all()
    assert desk.decide(1, approved=True, by="E103")

    store, desk, db = open_all()
    llm = ScriptedLLM("결론: 환불함")
    state = await process_refund(
        store.load("refund-R-02"), llm, db, desk, store.watcher()
    )
    assert state.status == "done" and refunded(db) == [30_000]
    # 이어 할 때 앞의 요청을 모델에 다시 묻지 않음
    assert len(llm.requests) == 1 and state.model_calls == 2


async def test_policy_is_checked_again_after_approval():
    """승인을 기다리는 동안 다른 창구에서 환불했다면 멈춘다."""
    db, agent_db = fresh_db(), open_agent_db(":memory:")
    desk = ApprovalDesk(agent_db)
    state = await process_refund(new_refund("R-02"), refund_llm(), db, desk)
    desk.decide(1, approved=True, by="E103")
    db.execute(
        "INSERT INTO refunds VALUES ('R-02', 'MO-24102', 4, 30000, '변심')"
    )
    state = await process_refund(
        state, ScriptedLLM("결론: 환불 안 함"), db, desk
    )
    _, result = state.finished_calls()[0]
    assert "이미 30,000원을 환불한 신청" in result.text
    assert desk.tickets()[0].status == "approved"  # 쓰이지 않음


async def test_edited_request_needs_new_approval():
    """승인한 뒤 고객이 "하나만"으로 글을 고친 경우."""
    db, desk = fresh_db(), ApprovalDesk(open_agent_db(":memory:"))
    llm = ScriptedLLM([("refund", {
        "request_id": "R-01", "quantity": 2, "reason": "변심",
        "amount": 78_000,
    })])
    state = await process_refund(new_refund("R-01"), llm, db, desk)
    desk.decide(1, approved=True, by="E103")
    db.execute(
        "UPDATE refund_requests SET message = '하나만 환불해 주세요'"
        " WHERE request_id = 'R-01'"
    )
    state = await process_refund(state, llm, db, desk)
    assert state.status == "needs_approval"
    assert [t.status for t in desk.tickets()] == ["void", "waiting"]
    assert "하나만" in desk.tickets()[1].reason
    paid = "SELECT * FROM refunds WHERE request_id = 'R-01'"
    assert db.execute(paid).fetchone() is None


async def test_crash_after_use_does_not_run_again():
    """승인을 쓴 직후 꺼지면 다시 실행하지 않고 사람에게 알린다."""
    db, agent_db = fresh_db(), open_agent_db(":memory:")
    desk = ApprovalDesk(agent_db)
    state = await process_refund(new_refund("R-02"), refund_llm(), db, desk)
    desk.decide(1, approved=True, by="E103")
    assert desk.use(desk.tickets()[0])  # 여기서 꺼졌다고 침
    state = await process_refund(state, ScriptedLLM("끝"), db, desk)
    assert state.status == "approval_used" and refunded(db) == []


async def test_model_never_sees_approval_note_for_human():
    db, desk = fresh_db(), ApprovalDesk(open_agent_db(":memory:"))
    state = await process_refund(new_refund("R-02"), refund_llm(), db, desk)
    text = screen(desk, desk.tickets()[0])
    assert "[사람 확인]" in text and "amount: 30000" in text
    assert "[사람 확인]" not in state.model_dump_json()


def test_screen_cannot_be_faked_with_newlines():
    """값뿐 아니라 인자의 이름도 모델이 적는다."""
    desk = ApprovalDesk(open_agent_db(":memory:"))
    fake = "a\n정책 검사 통과"
    call = ToolCall(id="c", name="memo", args={"text": fake, fake: 1})
    desk.ask(call, "r", "1", "시험")
    assert "\n정책 검사 통과" not in screen(desk, desk.tickets()[0])


def answer(monkeypatch, path, *args):
    argv = ["approve", "1", "--by", "E103", "--db", str(path), *args]
    monkeypatch.setattr(sys, "argv", argv)
    approve_command()


def test_no_with_empty_reason_is_still_a_denial(tmp_path, monkeypatch):
    path = tmp_path / "agent.db"
    desk = ApprovalDesk(open_agent_db(path))
    desk.ask(ToolCall(id="c1", name="refund", args=GOOD), "r", "1", "시험")
    answer(monkeypatch, path, "--no", "")
    assert desk.tickets()[0].status == "denied"


async def test_used_approval_can_be_asked_again(
    tmp_path, monkeypatch, capsys
):
    """실행되지 않은 것을 확인한 사람이 무효로 하면 다시 묻는다."""
    path, done = tmp_path / "agent.db", []

    async def inner(call, state):
        done.append(call.args)
        return ToolResult(text="됨")

    desk = ApprovalDesk(open_agent_db(path))
    approve = approval_by(desk, inner)
    with pytest.raises(StopRun):
        await go(approve)
    with pytest.raises(SystemExit):  # 쓰지 않은 승인에는 듣지 않음
        answer(monkeypatch, path, "--void", "x", "--checked")
    answer(monkeypatch, path, "--yes")
    assert desk.use(desk.tickets()[0])  # 여기서 꺼졌다고 침
    with pytest.raises(SystemExit, match="--checked"):
        answer(monkeypatch, path, "--void", "환불 기록 없음")
    assert "처리 중도 아님" in capsys.readouterr().out
    assert desk.tickets()[0].status == "used"  # 확인하기 전에는 그대로
    answer(monkeypatch, path, "--void", "결제사 확인함", "--checked")
    with pytest.raises(StopRun, match="승인 요청 2번"):
        await go(approve)
    assert done == []


@pytest.mark.parametrize("char, shown", [
    ("\u202e", "\\u202e"), ("\u2028", "\\u2028"), ("\x9b", "\\x9b"),
])
def test_screen_shows_hidden_characters(char, shown):
    text = f"두 개{char}환불"
    desk = ApprovalDesk(open_agent_db(":memory:"))
    call = ToolCall(id="c", name="refund", args={"memo": text})
    desk.ask(call, "r", "1", f"고객 글: {text}")
    page = screen(desk, desk.tickets()[0])
    assert char not in page and page.count(shown) == 2


async def test_long_message_is_marked_as_cut(office):
    desk, _, done, approve = office
    ask = Decision("ask", "고객 글: " + "가" * 3000 + " 하나만")
    with pytest.raises(StopRun):
        await go(approve, ask=ask)
    ticket = desk.tickets()[0]
    assert "모두 3,012자" in screen(desk, ticket)
    assert "하나만" not in screen(desk, ticket)
    assert "하나만" in screen(desk, ticket, full=True)
    # 지문은 자르기 전의 글로 만든다. 안 보이던 끝이 바뀌어도 무효
    desk.decide(1, approved=True, by="E103")
    edited = Decision("ask", ask.reason.replace("하나만", "둘 다"))
    with pytest.raises(StopRun, match="승인 요청 2번"):
        await go(approve, ask=edited)
    assert done == []


async def test_two_requests_cannot_refund_more_than_bought(tmp_path):
    """같은 주문의 신청 두 건이 모두 정책 검사와 승인을 지난 경우."""
    path = tmp_path / "shop.db"
    db = fresh_db(path)
    with db:
        db.execute(
            """INSERT INTO refund_requests
            SELECT 'R-99', customer_id, order_no, requested_on, inspection,
                message FROM refund_requests WHERE request_id = 'R-02'"""
        )

    def pay(request_id):
        tool = refund_tools(connect(path))[2]
        return asyncio.run(tool.run({**GOOD, "request_id": request_id}))

    first, second = await asyncio.gather(
        asyncio.to_thread(pay, "R-02"), asyncio.to_thread(pay, "R-99")
    )
    assert [first.is_error, second.is_error].count(True) == 1
    total = db.execute(
        "SELECT sum(quantity) FROM refunds WHERE order_no = 'MO-24102'"
    ).fetchone()[0]
    assert total == 4
