"""네 장치를 함께 붙였을 때. 켤 때마다 파일에서 다시 읽는다."""

import sys

import httpx2
import pytest
from starlette.responses import JSONResponse

sys.path.insert(0, "_steps/5-together")
from office import RIGHT, WRONG, Office  # noqa: E402
from swapped import swapped  # noqa: E402
from together import (  # noqa: E402
    KEYS, SCOPES, make_dispatch, may_approve, run_once, together
)
from window import open_window  # noqa: E402

from agentkit.effects import NoAnswer, resume_started  # noqa: E402
from agentkit.identity import with_identity  # noqa: E402
from agentkit.llm import ToolCall  # noqa: E402
from agentkit.loop import StopRun  # noqa: E402
from agentkit.state import RunState  # noqa: E402
from agentkit.tools import ToolResult  # noqa: E402

DONE = "결론: 발주함"
CALL = ToolCall(id="c1", name=RIGHT[0], args=RIGHT[1])


def facts(office) -> tuple:
    """실행의 끝, 승인, 우리 기록, 협력사 발주의 수."""
    return (
        office.state.status,
        [one.status for one in office.approvals.tickets()],
        [step.status for step in office.log.steps()],
        len(office.desk.orders()),
    )


async def approved(folder, off="", **more) -> Office:
    """승인까지 받고 한 번 더 실행한 상태."""
    office = Office(folder, [RIGHT], DONE, **more)
    await office.run()
    office.answer("E101")
    await office.run(off=off)
    return office


async def test_policy_refusal_leaves_nothing(tmp_path):
    office = Office(tmp_path, [WRONG], "결론: 확인 필요")
    await office.run()
    assert facts(office) == ("done", [], [], 0)
    assert "200개" in office.state.messages[-2].text


async def test_waiting_for_approval_leaves_no_order_record(tmp_path):
    office = Office(tmp_path, [RIGHT], DONE)
    for _ in range(2):  # 답하기 전에 다시 켜도 요청은 하나
        await office.run()
        assert facts(office) == ("needs_approval", ["waiting"], [], 0)


async def test_person_can_refuse(tmp_path):
    office = Office(tmp_path, [RIGHT], "결론: 확인 필요")
    await office.run()
    office.answer("E101", yes=False)
    await office.run()
    assert facts(office) == ("done", ["denied"], [], 0)


async def test_order_carries_both_names(tmp_path):
    office = await approved(tmp_path)
    assert facts(office) == ("done", ["used"], ["done"], 1)
    assert office.seen == ["신청 E105, 대신 purchase-agent"]


async def test_wrong_approver_is_asked_again(tmp_path):
    office = Office(tmp_path, [RIGHT], DONE)
    await office.run()
    office.answer("E104")
    await office.run()
    assert facts(office) == (
        "needs_approval", ["void", "waiting"], [], 0
    )
    office.answer("E101")
    await office.run()
    assert facts(office) == ("done", ["void", "used"], ["done"], 1)


def test_the_one_who_asked_cannot_approve(tmp_path, monkeypatch):
    office = Office(tmp_path)
    assert may_approve(office.db, CALL, "E101")
    assert not may_approve(office.db, CALL, "E999")
    monkeypatch.setattr("together.ASKED_BY", "E101")
    assert not may_approve(office.db, CALL, "E101")


async def test_off_right_after_using_the_approval(tmp_path):
    office = await approved(tmp_path, off="승인을 쓴 직후")
    await office.run()
    assert facts(office) == ("approval_used", ["used"], [], 0)
    # 사람이 협력사를 확인하고 무효로 하면 다시 묻고 한 번만 발주한다
    office.approvals.void(office.approvals.tickets()[0], "발주 없음")
    await office.run()
    office.answer("E101")
    await office.run()
    assert facts(office) == ("done", ["void", "used"], ["done"], 1)


@pytest.mark.parametrize("hours", [0, 5])
async def test_off_right_after_sending(tmp_path, hours):
    """승인이 만료됐어도 협력사에 있으면 그 결과를 적는다."""
    office = await approved(tmp_path, off="보낸 직후")
    assert facts(office) == ("꺼짐", ["used"], ["started"], 1)
    office.hours = hours
    await office.run()
    assert facts(office) == ("done", ["used"], ["done"], 1)


async def test_stock_came_in_after_sending(tmp_path):
    """꺼진 사이 재고가 차 정책이 거절할 발주도 결과부터 찾는다."""
    office = await approved(tmp_path, off="보낸 직후")
    office.db.execute("UPDATE stock SET on_hand = on_hand + 500")
    office.db.commit()
    await office.run()
    assert facts(office) == ("done", ["used"], ["done"], 1)


async def test_started_order_is_resent_while_approval_lives(tmp_path):
    office = await approved(tmp_path, off="보내기 직전")
    office.hours = 3
    await office.run()
    assert facts(office) == ("done", ["used"], ["done"], 1)


async def test_started_order_with_expired_approval(tmp_path):
    """협력사에 없고 승인도 만료됐으면 보내지 않고 사람에게 넘긴다."""
    office = await approved(tmp_path, off="보내기 직전")
    office.hours = 5
    await office.run()
    assert facts(office) == ("check_needed", ["used"], ["check"], 0)


async def test_voided_approval_does_not_resend(tmp_path):
    office = await approved(tmp_path, off="보내기 직전")
    office.approvals.void(office.approvals.tickets()[0], "보내지 않기로 함")
    await office.run()
    assert facts(office) == ("check_needed", ["void"], ["check"], 0)


async def test_approval_expired_before_use(tmp_path):
    office = Office(tmp_path, [RIGHT], DONE)
    await office.run()
    office.answer("E101")
    office.hours = 5
    await office.run()
    assert facts(office) == (
        "needs_approval", ["void", "waiting"], [], 0
    )


async def test_window_refuses_other_scope_and_other_request(tmp_path):
    """평소의 토큰은 조회만 되고, 다른 묶음의 발주는 보내지 못한다."""
    office = Office(tmp_path)
    async with open_window(office.desk, "P-01") as (supplier, _):
        assert await supplier.find("P-01/MP-1017") is None
        with pytest.raises(NoAnswer):
            await supplier.order("MP-1017", 200, "P-01/MP-1017")
        supplier.identity.scope = "orders:read orders:write"
        with pytest.raises(NoAnswer):
            await supplier.order("MP-1017", 200, "P-02/MP-1017")
        await supplier.order("MP-1017", 200, "P-01/MP-1017")
    assert len(office.desk.orders()) == 1


@pytest.mark.parametrize("build, expected", [
    (together, ("needs_approval", ["waiting"], [], 0)),
    (swapped, ("done", [], ["refused"], 0)),
])
async def test_run_once_outside_policy_blocks_the_right_order(
    tmp_path, build, expected
):
    """틀린 요청의 거절이 발주 기록으로 남아, 맞는 요청까지 막는다."""
    office = Office(tmp_path, [WRONG], [RIGHT], DONE, build=build)
    await office.run()
    assert facts(office) == expected


async def test_run_once_outside_approval_records_unsent_order(tmp_path):
    """승인을 기다릴 뿐인데 '시작함'으로 적힌다."""
    office = Office(tmp_path, [RIGHT], DONE, build=swapped)
    await office.run()
    assert facts(office) == ("needs_approval", ["waiting"], ["started"], 0)


async def test_started_order_still_needs_identity(tmp_path):
    """시작한 발주를 중복 막기로 바로 보내면 토큰의 범위가 모자란다."""
    office = await approved(tmp_path, off="보내기 직전")

    def past_identity(db, desk, log, supplier, tools):
        inner = run_once(make_dispatch(tools), log, KEYS, supplier.find)
        return resume_started(
            inner, log, KEYS, supplier.find, inner, lambda *_: True
        )

    office.build = past_identity
    await office.run()
    assert facts(office) == ("check_needed", ["used"], ["check"], 0)


@pytest.mark.parametrize("method, path, headers", [
    # 헤더에는 내 묶음, 주소에는 남의 묶음
    ("GET", "/orders?key=P-02/MP-1028", {"Idempotency-Key": "P-01/x"}),
    # 키를 헤더가 아니라 주소에 적음. 안쪽 창구는 키 없는 발주로 봄
    ("POST", "/orders?key=P-01/x", {}),
    ("POST", "/orders/1/cancel", {"Idempotency-Key": "P-01/x"}),
])
async def test_window_checks_the_key_it_will_use(
    tmp_path, method, path, headers
):
    """P-01용 토큰으로 P-02의 발주를 보거나 취소하지 못한다."""
    office = Office(tmp_path)
    body = '{"quantity": 50, "sku": "MP-1028"}'
    office.desk.receive("P-02/MP-1028", body, "")
    async with open_window(office.desk, "P-01") as (supplier, _):
        supplier.identity.scope = SCOPES["place_order"]
        headers = {**headers, "Authorization": (
            f"Bearer {await supplier.identity()}"
        )}
        async with httpx2.AsyncClient(headers=headers) as http:
            answer = await http.request(
                method, supplier.url + path,
                json={"sku": "MP-1017", "quantity": 200},
            )
    assert answer.status_code == 403
    assert [one["status"] for one in office.desk.orders()] == ["접수"]


@pytest.mark.parametrize("off", ["", "보낸 직후"])
async def test_found_result_is_redacted_too(tmp_path, monkeypatch, off):
    """꺼졌다가 조회로 찾은 결과도 가린 뒤 상태에 넣는다."""
    monkeypatch.setattr(
        "mulpure.supplier_api.SupplierDesk.shown",
        lambda self, row: JSONResponse({
            "order_no": row["order_no"], "status": "접수",
            "memo": "담당 010-1234-5678",
        }),
    )
    office = await approved(tmp_path, off=off)
    if off:
        await office.run()
    assert office.state.status == "done"
    assert "가림" in office.state.messages[-2].text
    assert "1234" not in office.state.model_dump_json()


def cautious(db, desk, log, supplier, tools):
    """다시 보내지 않는 설정. 정책과 승인은 이미 지난 뒤만 본다."""
    inner = run_once(
        make_dispatch(tools), log, KEYS, supplier.find, tries=1
    )
    inner = with_identity(inner, supplier.identity, SCOPES)
    return resume_started(
        inner, log, KEYS, supplier.find, inner, lambda *_: False
    )


@pytest.mark.parametrize("build, end, orders", [
    (together, "done", 2), (cautious, "check_needed", 1),
])
async def test_supplier_forgot_the_key(tmp_path, build, end, orders):
    """보관 기간이 지나 키가 지워지면 같은 키도 새 발주가 된다."""
    office = await approved(tmp_path, off="보낸 직후")
    with office.desk.db as db:
        db.execute("UPDATE supplier_orders SET idempotency_key = NULL")
    office.build = build
    await office.run()
    assert (office.state.status, len(office.desk.orders())) == (end, orders)


@pytest.mark.parametrize("tries, still_ok, orders", [
    (3, True, 6), (1, True, 2), (3, False, 3), (1, False, 1),
])
async def test_receiver_without_keys(tmp_path, tries, still_ok, orders):
    """키를 받지 않고 답도 늦는 거래처. 둘을 함께 막아야 한 번만 나간다."""
    received = []

    async def send(call, state) -> ToolResult:
        received.append(call.id)
        raise NoAnswer()  # 처리는 되고 답만 끊김

    async def find(key: str) -> None:
        return None  # 우리 키를 몰라 찾아 주지 못함

    log = Office(tmp_path).log
    inner = run_once(send, log, KEYS, find, tries=tries, pause=0)
    run = resume_started(
        inner, log, KEYS, find, inner, lambda *_: still_ok
    )
    state = RunState.start("", "", run_id="r", request_id="P-01")
    for _ in range(2):  # 멈춘 뒤 한 번 더 이어 함
        with pytest.raises(StopRun):
            await run(CALL, state)
    assert len(received) == orders
    assert log.get("P-01/MP-1017").status == "check"
