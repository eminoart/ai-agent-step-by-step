"""여러 테스트가 함께 쓰는 준비 과정."""

from pathlib import Path
from sqlite3 import Connection

from agentkit.approval import ApprovalDesk, utc_now
from agentkit.fake import ScriptedLLM
from agentkit.store import RunStore, open_agent_db
from mulpure.closing_llm import ClosingLLM
from mulpure.db import connect, fresh_db
from mulpure.refund_worker import Worker
from mulpure.tasks.refund_policy import refund_facts
from mulpure.tasks.refunds import new_refund, process_refund

R01 = {"quantity": 2, "reason": "변심", "amount": 78_000}


class Office:
    """모의 회사 하나. 웹과 작업자는 저마다 연결을 따로 연다."""

    def __init__(self, folder: Path):
        self.db_path = folder / "mulpure.db"
        self.agent_path = folder / "agent.db"
        self.db = fresh_db(self.db_path)
        self.agent_db = open_agent_db(self.agent_path)
        self.desk = ApprovalDesk(self.agent_db)
        self.store = RunStore(self.agent_db)

    async def ask(
        self, request_id: str = "R-01", args: dict = R01, now=utc_now
    ) -> None:
        call = ("refund", {"request_id": request_id, **args})
        state = await process_refund(
            new_refund(request_id), ScriptedLLM([call]), self.db,
            ApprovalDesk(self.agent_db, now), watch=self.store.watcher(),
        )
        assert state.status == "needs_approval"

    def worker(self, llm=None, now=utc_now) -> Worker:
        db: Connection = connect(self.db_path)
        agent_db = open_agent_db(self.agent_path)
        return Worker(db, agent_db, llm or ClosingLLM(), now)

    def paid(self, request_id: str = "R-01") -> int:
        return refund_facts(self.db, request_id)["paid_back"] or 0

    def status(self, request_id: str = "R-01") -> str:
        return self.store.load(f"refund-{request_id}").status
