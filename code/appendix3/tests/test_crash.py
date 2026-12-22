"""작업자 프로세스를 이어 하는 도중에 실제로 꺼 본다."""

import subprocess
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from agentkit.approval import utc_now

CRASH = Path(__file__).parents[1] / "_steps/1-crash/crash.py"


async def crash(office, tmp_path, moment):
    await office.ask()
    office.desk.decide(1, True, "E103")
    done = subprocess.run(
        [sys.executable, str(CRASH), str(tmp_path), moment]
    )
    assert done.returncode == 9
    assert await office.worker().resume_next() is None  # 표시가 남음
    return office.worker(now=lambda: utc_now() + timedelta(minutes=6))


async def test_killed_after_the_refund(office, tmp_path):
    worker = await crash(office, tmp_path, "환불한 결과를 저장한 뒤")
    assert (office.paid(), office.status()) == (78_000, "running")
    await worker.resume_next()
    assert (office.paid(), office.status()) == (78_000, "done")
    rows = office.db.execute("SELECT count(*) FROM refunds"
                             " WHERE request_id = 'R-01'").fetchone()
    assert rows[0] == 1


async def test_killed_before_saving_the_refund(office, tmp_path):
    """환불은 나갔고 기록은 없음. 답은 결제 기록과 같아야 한다."""
    worker = await crash(office, tmp_path, "환불하고 저장하기 전")
    assert (office.paid(), office.status()) == (78_000, "needs_approval")
    await worker.resume_next()
    assert (office.paid(), office.status()) == (78_000, "done")
    answer = office.store.load("refund-R-01").answer
    assert "78,000원" in answer and answer.endswith("결론: 환불함")


@pytest.mark.parametrize("again", [1, 2])
async def test_killed_after_using_the_approval(office, tmp_path, again):
    worker = await crash(office, tmp_path, "승인을 쓰고 환불하기 전")
    for _ in range(again):  # 다시 띄워도 멈춘 채로 둠
        await worker.resume_next()
    assert (office.paid(), office.status()) == (0, "approval_used")
