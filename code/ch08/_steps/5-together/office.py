"""한 걸음씩 켜고 끄며 보는 도우미. 켤 때마다 파일에서 다시 읽는다."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from together import together
from window import open_window

from agentkit.approval import ApprovalDesk
from agentkit.effects import StepLog
from agentkit.fake import ScriptedLLM, Turn
from agentkit.loop import run_agent
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from mulpure.db import fresh_db
from mulpure.supplier_api import SupplierDesk
from mulpure.tasks.purchase import new_purchase, purchase_tools

WRONG = ("place_order", {"sku": "MP-1017", "quantity": 90})
RIGHT = ("place_order", {"sku": "MP-1017", "quantity": 200})


class PowerOff(BaseException):
    """프로그램이 그 자리에서 꺼짐. 아무 코드도 이것을 잡지 않는다."""


class Office:
    def __init__(self, folder: Path, *turns: Turn, build: Callable = together):
        self.db = fresh_db(folder / "mulpure.db")
        self.folder, self.build = folder, build
        self.llm = ScriptedLLM(*turns)
        self.hours = 0  # 시계를 앞으로 돌린 시간
        self.seen: list[str] = []
        self.state = new_purchase("P-01")
        self.open()

    def open(self) -> None:
        """새로 켠 프로그램이 파일에서 읽는 것."""
        agent_db = open_agent_db(self.folder / "agent.db")
        self.store, self.log = RunStore(agent_db), StepLog(agent_db)
        self.approvals = ApprovalDesk(agent_db, now=self.now)
        self.desk = SupplierDesk(self.folder / "supplier.db")

    def now(self) -> datetime:
        return datetime.now(UTC) + timedelta(hours=self.hours)

    async def run(self, off: str = "") -> RunState:
        """한 번 실행한다. off에 적은 자리에서 꺼진다."""
        self.open()
        if self.state.model_calls:
            self.state = self.store.load(self.state.meta["run_id"])
        async with open_window(self.desk, "P-01") as (supplier, window):
            tools = purchase_tools(self.db, supplier)
            dispatch = self.build(
                self.db, self.approvals, self.log, supplier, tools
            )
            if off:
                self.power_off(off, supplier)
            try:
                self.state = await run_agent(
                    self.state, self.llm, tools, dispatch,
                    watch=self.store.watcher(),
                )
            except PowerOff:
                self.state.status = "꺼짐"
            self.seen += window.seen
        return self.state

    def power_off(self, when: str, supplier) -> None:
        order = supplier.order

        def before_start(*_):
            raise PowerOff

        async def before_send(*_):
            raise PowerOff

        async def after_send(*args):
            await order(*args)
            raise PowerOff

        if when == "승인을 쓴 직후":
            self.log.start = before_start
        else:
            supplier.order = {
                "보내기 직전": before_send, "보낸 직후": after_send
            }[when]

    def answer(self, by: str, yes: bool = True) -> None:
        """기다리는 승인 요청에 답한다."""
        [ticket] = self.approvals.tickets("status = 'waiting'")
        assert self.approvals.decide(ticket.id, yes, by)

    def line(self) -> str:
        """실행, 승인, 우리 기록, 협력사 기록을 한 줄로."""
        steps = [step.status for step in self.log.steps()]
        tickets = [one.status for one in self.approvals.tickets()]
        return (
            f"실행 {self.state.status} | 승인 {', '.join(tickets) or '없음'}"
            f" | 기록 {', '.join(steps) or '없음'}"
            f" | 협력사 발주 {len(self.desk.orders())}개"
        )
