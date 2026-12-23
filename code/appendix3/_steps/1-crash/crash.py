"""작업자를 이어 하는 도중 세 때에 일부러 꺼 본다."""

import asyncio
import os
import subprocess
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

from agentkit.approval import ApprovalDesk, utc_now
from agentkit.fake import ScriptedLLM
from agentkit.store import RunStore, open_agent_db
from mulpure.closing_llm import ClosingLLM
from mulpure.db import connect, fresh_db
from mulpure.refund_worker import Worker
from mulpure.tasks.refund_policy import refund_facts
from mulpure.tasks.refunds import new_refund, process_refund

ARGS = {
    "request_id": "R-01", "quantity": 2, "reason": "변심", "amount": 78000
}


class DyingLLM:
    """답을 부탁받는 순간 작업자가 꺼진다."""

    model = "가짜 모델"

    async def ask(self, request):
        os._exit(9)


async def prepare(folder: Path) -> None:
    """환불을 요청하고 승인까지 저장한다."""
    db = fresh_db(folder / "mulpure.db")
    agent_db = open_agent_db(folder / "agent.db")
    desk = ApprovalDesk(agent_db)
    await process_refund(
        new_refund("R-01"), ScriptedLLM([("refund", ARGS)]), db, desk,
        watch=RunStore(agent_db).watcher(),
    )
    desk.decide(1, True, "E103")


def worker_for(folder: Path, llm, now=utc_now) -> Worker:
    return Worker(
        connect(folder / "mulpure.db"), open_agent_db(folder / "agent.db"),
        llm, now,
    )


def die(folder: Path, moment: str) -> None:
    """이 프로세스는 이어 하던 도중에 꺼진다."""
    worker = worker_for(folder, DyingLLM())
    if moment == "환불하고 저장하기 전":
        worker.claims.renew = lambda run_id: os._exit(9)
    if moment == "승인을 쓰고 환불하기 전":
        use = worker.desk.use
        worker.desk.use = lambda ticket: use(ticket) and os._exit(9)
    asyncio.run(worker.resume_next())


def look(folder: Path, when: str) -> None:
    db = connect(folder / "mulpure.db")
    agent_db = open_agent_db(folder / "agent.db")
    paid = refund_facts(db, "R-01")["paid_back"] or 0
    state = RunStore(agent_db).load("refund-R-01")
    print(f"  {when}: 환불한 금액 {paid:,}원, 실행 상태 {state.status}")


async def main() -> None:
    for moment in (
        "환불한 결과를 저장한 뒤", "환불하고 저장하기 전",
        "승인을 쓰고 환불하기 전",
    ):
        print(f"{moment}에 꺼짐")
        # Windows는 아직 열린 데이터베이스 파일을 지우지 못한다
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
            folder = Path(name)
            await prepare(folder)
            subprocess.run(
                [sys.executable, __file__, name, moment], check=False
            )
            look(folder, "꺼진 직후")
            now = await worker_for(folder, ClosingLLM()).resume_next()
            print(f"  바로 다시 띄움: {now or '남은 표시 때문에 기다림'}")
            later = worker_for(
                folder, ClosingLLM(), lambda: utc_now() + timedelta(minutes=6)
            )
            await later.resume_next()
            look(folder, "시계를 6분 돌려 다시 띄움")


if __name__ == "__main__":
    # 꺼지는 프로세스의 출력도 차례대로 보이게 함
    sys.stdout.reconfigure(line_buffering=True)
    if len(sys.argv) == 3:
        die(Path(sys.argv[1]), sys.argv[2])
    else:
        asyncio.run(main())
