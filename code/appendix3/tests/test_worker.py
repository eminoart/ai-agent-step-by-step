"""작업자: 답이 나온 실행만, 한 번에 한 작업자만, 한 번만 환불한다."""

import asyncio
import threading
from datetime import timedelta

import pytest

from agentkit.approval import utc_now
from agentkit.claims import Claims, LostClaim
from agentkit.fake import ScriptedLLM
from mulpure.closing_llm import ClosingLLM
from mulpure.refund_worker import work


def later():
    """앞 작업자의 표시가 기한을 넘긴 때."""
    return utc_now() + timedelta(minutes=6)


async def test_approved_run_is_refunded_once(office):
    await office.ask()
    assert await office.worker().resume_next() is None  # 아직 답이 없음
    office.desk.decide(1, True, "E103")
    assert await office.worker().resume_next() == "refund-R-01"
    assert (office.paid(), office.status()) == (78_000, "done")
    assert office.store.load("refund-R-01").answer.endswith("결론: 환불함")
    assert await office.worker().resume_next() is None


async def test_denied_run_ends_without_refund(office):
    await office.ask()
    office.desk.decide(1, False, "E103", "하나만 돌려보낸다고 함")
    await office.worker().resume_next()
    assert (office.paid(), office.status()) == (0, "done")
    answer = office.store.load("refund-R-01").answer
    assert "하나만 돌려보낸다고 함" in answer
    assert answer.endswith("결론: 환불 안 함")


async def test_new_request_after_a_denial_waits_for_a_person(office):
    """거절 뒤 모델이 다른 금액으로 다시 요청하면 새 답을 기다린다."""
    await office.ask()
    office.desk.decide(1, False, "E103", "하나만 돌려보낸다고 함")
    one = {
        "request_id": "R-01", "quantity": 1, "reason": "변심",
        "amount": 36_000,
    }
    llm = ScriptedLLM("첫 요청 때 씀", [("refund", one)])
    llm.requests.append("첫 요청")  # 요청 번호가 겹치지 않게
    await office.worker(llm).resume_next()
    assert [t.status for t in office.desk.tickets()] == ["denied", "waiting"]
    assert await office.worker().resume_next() is None


async def test_words_changed_after_approval_ask_again(office):
    await office.ask()
    office.desk.decide(1, True, "E103")
    office.db.execute(
        "UPDATE refund_requests SET message = '하나만 환불해 주세요.'"
        " WHERE request_id = 'R-01'"
    )
    office.db.commit()
    await office.worker().resume_next()
    old, new = office.desk.tickets()
    assert (old.status, new.status) == ("void", "waiting")
    assert "하나만 환불해 주세요." in new.reason
    assert office.paid() == 0
    assert await office.worker().resume_next() is None


async def test_approval_that_expired_before_the_worker(office):
    await office.ask()
    office.desk.decide(1, True, "E103")
    await office.worker(
        now=lambda: utc_now() + timedelta(hours=5)
    ).resume_next()
    assert [t.status for t in office.desk.tickets()] == ["void", "waiting"]
    assert office.paid() == 0


async def test_two_workers_at_once(office):
    await office.ask()
    office.desk.decide(1, True, "E103")
    gate, found = threading.Barrier(2), []

    def one():
        worker = office.worker(SlowLLM())
        gate.wait()
        found.append(asyncio.run(worker.resume_next()))

    class SlowLLM(ClosingLLM):
        async def ask(self, request):
            await asyncio.sleep(0.2)
            return await super().ask(request)

    threads = [threading.Thread(target=one) for _ in range(2)]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert sorted(found, key=str) == [None, "refund-R-01"]
    assert (office.paid(), office.status()) == (78_000, "done")
    # 상태를 서로 덮어쓰지 않음: 답은 하나
    messages = office.store.load("refund-R-01").messages
    assert [m.role for m in messages] == ["user", "model", "tool", "model"]


async def test_finished_between_looking_and_taking(office):
    await office.ask()
    office.desk.decide(1, True, "E103")
    await office.worker().resume_next()
    late = office.worker(ScriptedLLM())  # 부르면 실패하는 모델
    await late.resume("refund-R-01")
    assert office.paid() == 78_000


async def test_error_waits_before_the_next_try(office, capsys):
    class BrokenLLM(ClosingLLM):
        async def ask(self, request):
            raise ConnectionError("모델 서버에 닿지 않음")

    await office.ask()
    office.desk.decide(1, True, "E103")
    await work(office.worker(BrokenLLM()), once=True)
    assert "ConnectionError" in capsys.readouterr().out
    assert office.status() == "running"
    assert await office.worker().resume_next() is None  # 아직 표시가 남음
    await office.worker(now=later).resume_next()
    assert (office.paid(), office.status()) == (78_000, "done")


async def test_worker_that_lost_its_claim_stops(office):
    """너무 느린 작업자는 다른 작업자가 잡은 뒤 상태를 덮어쓰지 않는다."""
    await office.ask()
    office.desk.decide(1, True, "E103")
    class VerySlowLLM(ClosingLLM):
        async def ask(self, request):
            await office.worker(now=later).resume_next()
            return await super().ask(request)

    with pytest.raises(LostClaim):
        await office.worker(VerySlowLLM()).resume_next()
    assert (office.paid(), office.status()) == (78_000, "done")


def test_claims_are_taken_by_one(office):
    first, second = Claims(office.agent_db), Claims(office.agent_db)
    assert first.take("r") and not second.take("r")
    second.release("r")  # 남의 표시는 지우지 못함
    assert not second.take("r")
    second.now = later
    assert second.take("r")
    with pytest.raises(LostClaim):
        first.renew("r")
    second.release("r")
    assert first.take("r")
