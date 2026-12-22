"""멈춘 실행을 되살리는 길과, 다시 시작한 실행을 가로채지 않는 것."""

import subprocess
import sys
from datetime import timedelta

import pytest

from agentkit.approval import utc_now
from agentkit.fake import ScriptedLLM
from agentkit.llm import Message, ToolCall
from helpers import R01
from mulpure.closing_llm import ClosingLLM
from mulpure.refund_worker import work
from mulpure.tasks import refunds
from test_web import open_web


def after(minutes):
    return lambda: utc_now() + timedelta(minutes=minutes)


class BrokenLLM(ClosingLLM):
    async def ask(self, request):
        raise ConnectionError("모델 서버에 닿지 않음")


async def test_voided_run_asks_again(office):
    """승인을 쓰고 환불하기 전에 꺼진 실행을 사람이 되살린다."""
    await office.ask()
    office.desk.decide(1, True, "E103")
    office.desk.use(office.desk.tickets()[0])
    await office.worker().resume_next()
    assert office.status() == "approval_used"
    # 무효로 하기 전에는 건드리지 않음
    assert await office.worker().resume_next() is None
    subprocess.run(
        [sys.executable, "-m", "agentkit.approve", "1", "--by", "E103",
         "--void", "환불되지 않음", "--checked",
         "--db", str(office.agent_path)], check=True,
    )
    assert await office.worker().resume_next() == "refund-R-01"
    assert [t.status for t in office.desk.tickets()] == ["void", "waiting"]
    assert office.paid() == 0
    office.desk.decide(2, True, "E103")
    await office.worker().resume_next()
    assert (office.paid(), office.status()) == (78_000, "done")


async def test_started_run_is_not_taken(office, tmp_path, monkeypatch):
    """거절로 끝난 신청을 다시 시작하는 도중에 작업자가 돈다."""
    await office.ask()
    office.desk.decide(1, False, "E103", "하나만 돌려보낸다고 함")
    await office.worker().resume_next()
    assert office.status() == "done"
    taken = []

    class WatchedLLM(ScriptedLLM):
        async def ask(self, request):
            if self.requests:  # 신청을 읽은 뒤, 다음 답을 기다리는 동안
                taken.append(await office.worker().resume_next())
            return await super().ask(request)

    llm = WatchedLLM(
        [("get_refund_request", {"request_id": "R-01"})],
        [("refund", {"request_id": "R-01", **R01})],
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["refunds", "start", "R-01"])
    monkeypatch.setattr(refunds, "ask_llm", lambda *_: llm)
    await refunds.main()
    assert taken == [None]
    assert office.status() == "needs_approval"
    assert office.desk.tickets()[-1].status == "waiting"
    office.desk.decide(2, True, "E103")  # 끝나면 표시를 놓아 이어 할 수 있음
    assert await office.worker().resume_next() == "refund-R-01"
    assert office.paid() == 78_000


async def test_start_does_not_take_a_run_from_the_worker(
    office, tmp_path, monkeypatch
):
    await office.ask()
    office.worker().claims.take("refund-R-01")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["refunds", "start", "R-01"])
    with pytest.raises(SystemExit, match="하는 중"):
        await refunds.main()
    assert office.status() == "needs_approval"


async def test_only_a_refund_ends_as_refunded(office):
    """도중에 버려진 실행을 이어받아도 환불했다고 말하지 않는다."""
    state = refunds.new_refund("R-01")
    read = ToolCall(
        id="c", name="get_refund_request", args={"request_id": "R-01"}
    )
    state.messages.append(Message(role="model", calls=[read]))
    state.pending = [read]
    with pytest.raises(ValueError, match="환불 도구"):
        await refunds.process_refund(
            state, ClosingLLM(), office.db, office.desk
        )


async def test_three_failures_stop_and_show(office, capsys):
    await office.ask()
    office.desk.decide(1, True, "E103")
    for turn in range(5):
        worker = office.worker(BrokenLLM(), after(turn * 6))
        await work(worker, once=True)
    assert capsys.readouterr().out.count("ConnectionError") == 3
    screen = open_web(office).get("/").text
    assert "3번 실패" not in screen  # 셋째 표시의 기한이 아직 남음
    office.agent_db.execute("UPDATE claims SET until = '2026-01-01'")
    office.agent_db.commit()
    assert "3번 실패" in open_web(office).get("/").text
    worker = office.worker(now=after(60))
    assert await worker.resume_next() is None
    worker.claims.retry()  # 원인을 고친 사람이 다시 하게 함
    await worker.resume_next()
    assert (office.paid(), office.status()) == (78_000, "done")
