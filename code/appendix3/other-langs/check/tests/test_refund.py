"""스프링 서버의 환불: 승인, 멱등성 키, 끊김, 시간 초과, 토큰."""

import asyncio
import json

import langs
import pytest
from faulty import faulty
from langs import SPRING, is_built
from mcp.client.oauth import AuthorizationRequiredError
from mcp.shared.exceptions import MCPError
from refund import (
    EFFECTS, fake_model, process_refund, refund_server, sender,
    server_refunds,
)

from agentkit.approval import ApprovalDesk
from agentkit.effects import StepLog
from agentkit.fake import ScriptedLLM
from agentkit.loop import StopRun
from agentkit.mcp_client import mcp_tools
from agentkit.store import RunStore, open_agent_db
from mulpure.db import fresh_db
from mulpure.local import free_port
from mulpure.tasks.refunds import new_refund

pytestmark = pytest.mark.skipif(not is_built(SPRING), reason="만들지 않음")
TOKEN = "test-token-" + "0" * 32
R01 = {"request_id": "R-01", "quantity": 2, "reason": "변심",
       "amount": 78000}


@pytest.fixture
def url(tmp_path):
    with refund_server(TOKEN, tmp_path / "refunds") as address:
        yield address


class Office:
    """한 신청의 실행을 저장하고 이어 하는 파이썬 쪽."""

    def __init__(self, folder):
        self.db = fresh_db()
        self.agent_db = open_agent_db(folder / "agent.db")
        self.store = RunStore(self.agent_db)
        self.log = StepLog(self.agent_db)
        self.desk = ApprovalDesk(self.agent_db)

    async def run(self, url, state=None, llm=None, timeout=30):
        """state가 없으면 저장한 실행을 이어 한다."""
        state = state or self.store.load("refund-R-01")
        await process_refund(
            state, llm or fake_model(state), url, TOKEN, self.db,
            self.agent_db, self.store.watcher(), timeout)
        saved = self.store.load("refund-R-01")
        assert saved == state  # 멈춘 상태가 저장돼 있다
        return state

    async def approved(self, url):
        await self.run(url, new_refund("R-01"))
        assert self.desk.decide(1, True, "E103")


@pytest.fixture
def office(tmp_path):
    return Office(tmp_path)


async def call(url, name, **args):
    async with mcp_tools(url, EFFECTS, token=sender(TOKEN)) as tools:
        return await next(t for t in tools if t.name == name).run(args)


async def test_refund_only_after_approval(url, office):
    async with faulty(url, []) as (address, box):
        state = await office.run(address, new_refund("R-01"))
        assert state.status == "needs_approval"
        assert (await office.run(address)).status == "needs_approval"
        assert box.refunds == 0  # 부르지도 않았다
        assert await server_refunds(url, TOKEN) == []

        office.desk.decide(1, True, "E103")
        state = await office.run(address)
        assert state.status == "done" and box.refunds == 1
        # 같은 신청을 처음부터 다시 해도 적어 둔 결과를 준다
        again = await office.run(address, new_refund("R-01"))
        assert again.status == "done" and box.refunds == 1
    rows = await server_refunds(url, TOKEN)
    assert [r["amount"] for r in rows] == [78000]


async def test_denied_and_wrong_amount_never_reach_the_server(url, office):
    wrong = ScriptedLLM([("refund", {**R01, "amount": 84000})], "결론: 끝")
    async with faulty(url, []) as (address, box):
        state = await office.run(address, new_refund("R-01"), wrong)
        assert "금액이 다름" in state.finished_calls()[0][1].text
        await office.run(address, new_refund("R-01"))
        office.desk.decide(1, False, "E103", "고객이 취소함")
        await office.run(address)
        assert box.refunds == 0


async def test_model_never_sees_the_key(url, office):
    state = new_refund("R-01")
    llm = fake_model(state)
    await office.run(url, state, llm)
    names = {tool.name for tool in llm.requests[0].tools}
    assert names == {"get_refund_request", "get_purchase", "refund"}
    assert "idempotency_key" not in llm.requests[0].model_dump_json()


async def test_cut_after_saving_refunds_once(url, office):
    """서버가 저장한 직후 답이 끊겨도, 이어 하면 환불은 한 번이다."""
    async with faulty(url, ["cut"]) as (address, box):
        await office.approved(address)
        state = await office.run(address)
        assert state.status == "check_needed"
        assert state.pending[0].name == "refund"
        assert office.log.get("refund/R-01").status == "started"
        assert office.desk.tickets()[0].status == "used"
        assert len(await server_refunds(url, TOKEN)) == 1

        state = await office.run(address)
        assert state.status == "done"
        assert "78,000원 환불됨" in state.finished_calls()[0][1].text
        assert box.refunds == 1  # 다시 보내지 않고 물어서 알았다
    assert len(await server_refunds(url, TOKEN)) == 1


async def test_server_that_is_off_leaves_a_run_to_resume(url, office):
    await office.approved(url)
    state = await office.run(f"http://127.0.0.1:{free_port()}/mcp")
    assert state.status == "check_needed" and state.pending
    assert (await office.run(url)).status == "done"
    assert len(await server_refunds(url, TOKEN)) == 1


async def test_late_answer_is_not_a_failure(url, office):
    async with faulty(url, ["late"], wait=5) as (address, box):
        await office.approved(address)
        state = await office.run(address, timeout=2)
        assert state.status == "done" and box.refunds == 1
        result = state.finished_calls()[0][1]
        assert "환불됨" in result.text and not result.is_error
    assert len(await server_refunds(url, TOKEN)) == 1


async def test_slow_request_and_its_retry_refund_once(url, office):
    """먼저 보낸 요청이 늦게 도착해도 같은 키라 한 번만 처리된다."""
    async with faulty(url, ["slow"], wait=5) as (address, box):
        await office.approved(address)
        state = await office.run(address, timeout=2)
        assert state.status == "done" and box.refunds == 2
        await asyncio.sleep(5)  # 늦은 요청이 도착할 때까지
        assert box.answered == 2
    assert len(await server_refunds(url, TOKEN)) == 1


async def test_same_key_same_answer_other_amount_refused(url):
    first = await call(url, "refund", idempotency_key="k1", **R01)
    again = await call(url, "refund", idempotency_key="k1", **R01)
    assert first == again and not first.is_error
    other = await call(
        url, "refund", idempotency_key="k1", **{**R01, "amount": 1000})
    assert other.is_error and "다른 내용" in other.text
    second = await call(url, "refund", idempotency_key="k2", **R01)
    assert second.is_error and "이미 환불한 신청" in second.text
    assert len(await server_refunds(url, TOKEN)) == 1


async def test_same_key_at_the_same_time(url):
    results = await asyncio.gather(*(
        call(url, "refund", idempotency_key="k1", **R01) for _ in range(8)))
    assert {r.text for r in results} == {"R-01: 78,000원 환불됨"}
    assert len(await server_refunds(url, TOKEN)) == 1


async def test_refund_and_key_are_saved_together(url):
    """키를 적지 못하면(100자 넘음) 환불도 남지 않는다."""
    with pytest.raises(ExceptionGroup) as caught:
        await call(url, "refund", idempotency_key="k" * 101, **R01)
    assert caught.group_contains(StopRun)
    assert await server_refunds(url, TOKEN) == []


async def test_order_cannot_be_refunded_beyond_what_was_paid(url):
    """R-08과 R-31은 65,000원짜리 같은 주문이다."""
    args = {"quantity": 3, "reason": "변심", "amount": 40000}
    both = await asyncio.gather(*(
        call(url, "refund", idempotency_key=n, request_id=n, **args)
        for n in ("R-08", "R-31")))
    assert sorted(r.is_error for r in both) == [False, True]
    for amount in (0, -1000):
        bad = {**args, "amount": amount, "request_id": "R-01"}
        assert (await call(url, "refund", idempotency_key="z", **bad)).is_error


async def test_paid_amount_holds_at_the_mysql_default_isolation(tmp_path):
    """연결의 기본값이 REPEATABLE READ여도 한도를 넘지 않는다."""
    pairs = range(20)  # 주문마다 65,000원, 신청 둘
    extra = tmp_path / "data.sql"
    extra.write_text("\n".join(
        f"INSERT INTO payments VALUES ('T-{n}', 65000);"
        f"INSERT INTO refund_requests VALUES ('A-{n}', 'T-{n}'),"
        f" ('B-{n}', 'T-{n}');" for n in pairs), "utf-8")
    args = {"quantity": 3, "reason": "변심", "amount": 40000}
    with refund_server(
        TOKEN, tmp_path / "refunds",
        f"--spring.sql.init.data-locations={extra.as_uri()}",
        "--spring.datasource.hikari.transaction-isolation="
        "TRANSACTION_REPEATABLE_READ",
    ) as url:
        async with mcp_tools(url, EFFECTS, token=sender(TOKEN)) as tools:
            refund = next(t for t in tools if t.name == "refund")
            for n in pairs:
                both = await asyncio.gather(*(
                    refund.run({"idempotency_key": r, "request_id": r, **args})
                    for r in (f"A-{n}", f"B-{n}")))
                assert sorted(r.is_error for r in both) == [False, True]
        assert len(await server_refunds(url, TOKEN)) == len(pairs)


async def test_unknown_reason_is_refused_not_unknown(url):
    """늘 틀리는 요청은 장애가 아니라 거절로 답해야 다시 보내지 않는다."""
    wrong = {**R01, "reason": "정해 둔 네 가지가 아닌 아주 긴 까닭을 적음"}
    answer = await call(url, "refund", idempotency_key="k1", **wrong)
    assert answer.is_error and "가운데 하나" in answer.text


async def test_token_is_checked(url):
    async def connect(**options):
        async with mcp_tools(url, EFFECTS, **options):
            pass

    with pytest.raises(AuthorizationRequiredError):
        await connect(token=sender("wrong-" + TOKEN))
    with pytest.raises(ExceptionGroup) as caught:
        await connect()
    assert caught.group_contains(MCPError)


def test_no_refund_tool_or_start_without_a_token(tmp_path):
    with pytest.raises(RuntimeError):  # 켜지지 않는다
        with refund_server("", tmp_path / "refunds"):
            pass


async def test_records_survive_a_restart(tmp_path):
    for _ in range(2):
        with refund_server(TOKEN, tmp_path / "refunds") as url:
            answer = await call(url, "refund", idempotency_key="k1", **R01)
            assert not answer.is_error
            found = await call(url, "find_refund", idempotency_key="k1")
            assert json.loads(found.text)["found"]
            assert len(await server_refunds(url, TOKEN)) == 1


async def test_refund_survives_a_kill_right_after_the_answer(
    tmp_path, office, monkeypatch
):
    """환불됨이라고 답했으면 바로 강제로 꺼도 기록이 남아 있다."""
    started, popen = [], langs.subprocess.Popen

    def remember(*args, **options):
        started.append(popen(*args, **options))
        return started[-1]

    monkeypatch.setattr(langs.subprocess, "Popen", remember)
    with refund_server(TOKEN, tmp_path / "refunds") as url:
        await office.approved(url)
        assert (await office.run(url)).status == "done"
        started[0].kill()  # kill -9와 같음
    with refund_server(TOKEN, tmp_path / "refunds") as url:
        assert len(await server_refunds(url, TOKEN)) == 1
