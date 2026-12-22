"""작업자: 답이 나온 환불 실행을 찾아 하나씩 이어 한다."""

import argparse
import asyncio
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from sqlite3 import Connection

from agentkit.approval import ApprovalDesk, utc_now
from agentkit.claims import Claims
from agentkit.llm import LLM, GeminiLLM
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import ToolResult
from mulpure.closing_llm import ClosingLLM
from mulpure.db import connect
from mulpure.tasks.refund_policy import refund_facts
from mulpure.tasks.refunds import process_refund
from mulpure.tasks.stock import show_step

# 끝나지 않았고, 마지막 승인 요청에 답이 나온 실행.
# approval_used로 멈춘 것은 사람이 승인을 무효로 한 뒤에만 이어 한다
READY = """
SELECT run_id FROM (
    SELECT run_id, status, (
        SELECT status FROM approvals WHERE run_id = runs.run_id
        ORDER BY id DESC LIMIT 1
    ) AS ticket FROM runs
)
WHERE status IN ('needs_approval', 'running') AND ticket != 'waiting'
    OR status = 'approval_used' AND ticket = 'void'
ORDER BY run_id"""


class Worker:
    def __init__(
        self, db: Connection, agent_db: Connection, llm: LLM,
        now: Callable[[], datetime] = utc_now,
    ):
        self.db = db
        self.agent_db = agent_db
        self.llm = llm
        self.store = RunStore(agent_db)
        self.desk = ApprovalDesk(agent_db, now)
        self.claims = Claims(agent_db, now)

    async def resume_next(self) -> str | None:
        """이어 할 실행 하나를 잡아 멈출 때까지 진행한다. 없으면 None."""
        for row in self.agent_db.execute(READY).fetchall():
            run_id = row["run_id"]
            if not self.claims.take(run_id):
                continue  # 다른 작업자가 하는 중
            await self.resume(run_id)
            # 오류가 나면 여기 오지 않음. 표시의 기한이 지나야 다시 잡음
            self.claims.release(run_id)
            return run_id
        return None

    async def resume(self, run_id: str) -> None:
        state = self.store.load(run_id)  # 잡은 뒤에 읽어야 최신
        if state.status == "done":
            return
        print(f"[이어 하기] {run_id}")
        self.fill_paid(state)
        watch = self.claims.watcher(run_id, self.store.watcher(show_step))
        await process_refund(
            state, self.llm, self.db, self.desk, watch=watch
        )

    def fill_paid(self, state: RunState) -> None:
        """환불 직후, 결과를 저장하기 전에 꺼졌으면 결과를 채운다."""
        request_id = state.meta["request_id"]
        paid = refund_facts(self.db, request_id)["paid_back"]
        if not paid or not state.pending:
            return
        call = state.pending[0]
        if call.name == "refund":
            text = f"{request_id}: {paid:,}원 환불됨"
            print(f"  [결제 기록에서 찾은 결과] {text}")
            state.finish_call(call, ToolResult(text=text))


async def work(worker: Worker, once: bool) -> None:
    while True:
        try:
            found = await worker.resume_next()
        except Exception as error:  # 하나가 실패해도 다음 실행은 함
            print(f"[오류] {type(error).__name__}: {error}")
            await asyncio.sleep(1)
            continue
        if not found and once:
            return
        if not found:
            await asyncio.sleep(1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--once", action="store_true", help="할 일이 없으면 끝냄"
    )
    parser.add_argument(
        "--retry", action="store_true", help="3번 실패해 멈춘 실행도 다시 함"
    )
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not Path("mulpure.db").exists():
        raise SystemExit("먼저 실행: python -m mulpure.tasks.refunds reset")
    llm = GeminiLLM() if args.live else ClosingLLM()
    worker = Worker(connect("mulpure.db"), open_agent_db(), llm)
    if args.retry:
        worker.claims.retry()
    try:
        asyncio.run(work(worker, args.once))
    except KeyboardInterrupt:
        print("작업자를 끝냄")


if __name__ == "__main__":
    main()
