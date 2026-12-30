"""사람 승인: 화면에서 본 그대로를 고정하고 한 번만 쓰게 한다."""

import hashlib
import json
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import AwareDatetime, BaseModel, Json

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch, StopRun
from agentkit.policy import Approval, Decision
from agentkit.state import RunState
from agentkit.tools import ToolResult, failed

TABLE = """
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL,
    call_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    args TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'waiting',
    expires_at TEXT NOT NULL,
    decided_by TEXT NOT NULL DEFAULT '',
    decided_at TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
)"""


class Ticket(BaseModel):
    """승인 요청 하나."""

    id: int
    run_id: str
    call_id: str
    tool: str
    args: Json[dict[str, Any]]
    policy_version: str
    fingerprint: str
    reason: str
    # waiting, approved, denied, used(실행에 씀), void(무효)
    status: str
    expires_at: AwareDatetime  # 시간대가 없으면 읽지 않고 오류
    decided_by: str
    decided_at: str
    note: str


def fingerprint(call: ToolCall, policy_version: str, reason: str) -> str:
    """무엇을 보고 승인했는지 나타내는 값. 하나라도 바뀌면 달라진다."""
    body = [call.name, call.args, policy_version, reason]
    text = json.dumps(body, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def utc_now() -> datetime:
    return datetime.now(UTC)


class ApprovalDesk:
    """승인 요청과 답을 데이터베이스에 남긴다."""

    def __init__(
        self,
        db: sqlite3.Connection,
        now: Callable[[], datetime] = utc_now,
        valid_for: timedelta = timedelta(hours=4),
    ):
        self.db = db
        self.now = now
        self.valid_for = valid_for
        db.row_factory = sqlite3.Row
        db.execute(TABLE)

    def tickets(self, where: str = "1", *values: Any) -> list[Ticket]:
        rows = self.db.execute(
            f"SELECT * FROM approvals WHERE {where} ORDER BY id", values
        )
        return [Ticket.model_validate(dict(row)) for row in rows]

    def latest(self, run_id: str, call_id: str) -> Ticket | None:
        found = self.tickets("run_id = ? AND call_id = ?", run_id, call_id)
        return found[-1] if found else None

    def ask(
        self, call: ToolCall, run_id: str, version: str, reason: str
    ) -> int:
        """승인 요청을 만들고 번호를 준다. 실행은 하지 않는다."""
        with self.db:
            return self.db.execute(
                """INSERT INTO approvals (run_id, call_id, tool, args,
                policy_version, fingerprint, reason, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [run_id, call.id, call.name,
                 json.dumps(call.args, ensure_ascii=False),
                 version, fingerprint(call, version, reason), reason,
                 (self.now() + self.valid_for).isoformat()],
            ).lastrowid

    def decide(
        self, ticket_id: int, approved: bool, by: str, note: str = ""
    ) -> bool:
        """기다리는 요청에만, 만료 전에만 답할 수 있다."""
        return self._mark(
            ticket_id, "waiting", status="approved" if approved else "denied",
            decided_by=by, decided_at=self.now().isoformat(), note=note,
        )

    def use(self, ticket: Ticket) -> bool:
        """approved를 used로 바꾼 한 번만 True."""
        return self._mark(ticket.id, "approved", status="used")

    def _mark(self, ticket_id: int, old: str, **new: str) -> bool:
        """상태가 old일 때만 바꾼다. 기한은 글자가 아니라 시각으로 견준다."""
        found = self.tickets("id = ?", ticket_id)
        if not found or found[0].expires_at <= self.now():
            return False
        columns = ", ".join(f"{name} = ?" for name in new)
        with self.db:
            return self.db.execute(
                f"UPDATE approvals SET {columns} WHERE id = ? AND status = ?",
                [*new.values(), ticket_id, old],
            ).rowcount == 1

    def void(self, ticket: Ticket, why: str) -> None:
        with self.db:
            self.db.execute(
                "UPDATE approvals SET status = 'void', note = ? WHERE id = ?",
                [why, ticket.id],
            )

    def problem(self, ticket: Ticket, mark: str) -> str:
        """이 요청을 더 쓸 수 없는 까닭. 괜찮으면 빈 글."""
        if ticket.fingerprint != mark:
            return "승인을 요청한 뒤 인자, 정책, 근거 가운데 하나가 바뀜"
        if ticket.expires_at <= self.now():
            return "승인 기한이 지남"
        return ""


def approval_by(desk: ApprovalDesk, inner: Dispatch) -> Approval:
    """승인받은 요청만 inner로 넘긴다."""

    async def approve(
        call: ToolCall, state: RunState, version: str, decision: Decision
    ) -> ToolResult:
        run_id = state.meta["run_id"]
        ticket = desk.latest(run_id, call.id)
        if ticket and ticket.status in ("waiting", "approved"):
            mark = fingerprint(call, version, decision.reason)
            why = desk.problem(ticket, mark)
            if why:
                desk.void(ticket, why)
                ticket = None
        if ticket is None or ticket.status == "void":
            new_id = desk.ask(call, run_id, version, decision.reason)
            raise StopRun("needs_approval", f"승인 요청 {new_id}번")
        if ticket.status == "waiting":
            raise StopRun("needs_approval", f"승인 요청 {ticket.id}번")
        if ticket.status == "denied":
            return failed(
                f"담당자가 거절함: {ticket.note}. 같은 요청은 다시 하지 말 것"
            )
        if not desk.use(ticket):
            # 실행 도중 꺼졌을 수 있음. 다시 실행하지 않음
            raise StopRun(
                "approval_used", f"{ticket.id}번을 이미 씀. 결과 확인 필요"
            )
        return await inner(call, state)

    return approve


def one_line(text: str, limit: int = 40) -> str:
    """승인 화면에 끼워 넣을 이름. 줄을 나누지 못하고 길지도 않게 한다."""
    flat = json.dumps(text[:limit], ensure_ascii=False)[1:-1]
    return flat if len(text) <= limit else f"{flat} [잘림]"
