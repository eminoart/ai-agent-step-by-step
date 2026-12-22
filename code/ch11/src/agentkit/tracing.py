"""추적과 감사 기록: 고치려고 보는 자료와 책임을 가리는 자료를 나눈다.

  uv run python -m agentkit.tracing show [실행 이름]
  uv run python -m agentkit.tracing audit
  uv run python -m agentkit.tracing tidy --days 30
"""

import argparse
import hashlib
import json
import sqlite3
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch, StopRun, Watch
from agentkit.redact import redact
from agentkit.state import RunState
from agentkit.store import open_agent_db
from agentkit.tools import Tool, ToolResult

SPANS = """
CREATE TABLE IF NOT EXISTS spans (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL,
    name TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    seconds REAL NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    error TEXT NOT NULL,
    detail TEXT NOT NULL
)"""

AUDIT = """
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    run_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    result TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    previous TEXT NOT NULL,
    hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
BEGIN SELECT RAISE(ABORT, '감사 기록은 고칠 수 없음'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
BEGIN SELECT RAISE(ABORT, '감사 기록은 지울 수 없음'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_replace BEFORE INSERT ON audit
WHEN EXISTS (SELECT 1 FROM audit WHERE id = NEW.id)
BEGIN SELECT RAISE(ABORT, '감사 기록은 바꿔 넣을 수 없음'); END;
PRAGMA user_version = 1;
"""


def utc_now() -> datetime:
    return datetime.now(UTC)


class Tracer:
    """실행의 걸음마다 한 줄씩 남긴다. 이름은 OpenTelemetry를 따른다."""

    def __init__(
        self,
        db: sqlite3.Connection,
        agent: str,
        model: str,
        content: bool = False,  # 켜면 가린 내용도 남김
        now: Callable[[], datetime] = utc_now,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.db, self.agent, self.model = db, agent, model
        self.content, self.now, self.clock = content, now, clock
        db.execute(SPANS)

    def watcher(self, state: RunState, also: Watch | None = None) -> Watch:
        """state는 곧 시작할 실행. 이어 하면 하던 곳부터 센다."""
        before = state.model_copy(deep=True)
        began = last = self.clock()

        def watch(state: RunState) -> None:
            nonlocal before, last
            now = self.clock()
            self.add_step(before, state, now - last)
            before, last = state.model_copy(deep=True), now
            if state.status != "running":
                error = "" if state.status == "done" else state.status
                self.add(
                    state, f"invoke_agent {self.agent}", now - began, error
                )
            if also:
                also(state)

        return watch

    def add_step(
        self, before: RunState, state: RunState, seconds: float
    ) -> None:
        last = state.messages[-1]
        if state.model_calls > before.model_calls:
            text = [last.text, *(show_call(call) for call in last.calls)]
            used = [
                state.usage.input - before.usage.input,
                state.usage.output - before.usage.output,
            ]
            name, error = f"chat {self.model}", ""
            self.add(state, name, seconds, error, " ".join(text), *used)
        elif len(state.messages) > len(before.messages):
            call = before.pending[0]
            error = "tool_error" if last.is_error else ""
            detail = f"{show_call(call)} -> {last.text}"
            name = f"execute_tool {call.name}"
            self.add(state, name, seconds, error, detail)
        elif state.pending:  # 실행하기 전에 멈춤
            name = f"execute_tool {state.pending[0].name}"
            self.add(state, name, seconds, state.status, state.note)

    def add(
        self, state: RunState, name: str, seconds: float,
        error: str = "", detail: str = "", tokens_in: int = 0,
        tokens_out: int = 0,
    ) -> None:
        detail = redact(detail) if self.content else ""
        with self.db:
            self.db.execute(
                """INSERT INTO spans (run_id, name, ended_at, seconds,
                input_tokens, output_tokens, error, detail)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    state.meta["run_id"], name, self.now().isoformat(),
                    seconds, tokens_in, tokens_out, error, detail,
                ],
            )


def show_call(call: ToolCall) -> str:
    return f"{call.name} {json.dumps(call.args, ensure_ascii=False)}"


def show_run(db: sqlite3.Connection, run_id: str) -> str:
    """실행 하나를 위에서 아래로. 안쪽 걸음은 들여 쓴다."""
    rows = db.execute(
        "SELECT * FROM spans WHERE run_id = ? ORDER BY id", [run_id]
    ).fetchall()
    lines, steps = [run_id], []
    for row in rows:
        text = f"{row['name']}  {row['seconds']:.1f}초"
        if row["input_tokens"]:
            text += f"  토큰 {row['input_tokens']}/{row['output_tokens']}"
        text += f"  [{row['error']}]" if row["error"] else ""
        if row["name"].startswith("invoke_agent"):
            lines += [text, *steps]
            steps = []
            continue
        steps.append(f"  {text}")
        if row["detail"]:
            steps.append(f"      {row['detail'][:90]}")
    return "\n".join(lines + steps)


class AuditLog:
    """덧붙이기만 하는 기록. 앞줄의 해시를 이어 고친 흔적을 찾는다."""

    def __init__(
        self,
        db: sqlite3.Connection,
        now: Callable[[], datetime] = utc_now,
    ):
        self.db, self.now = db, now
        db.row_factory = sqlite3.Row
        db.isolation_level = None  # 시작과 끝을 직접 적음
        made = db.execute("PRAGMA user_version").fetchone()[0]
        if made and not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'audit'"
        ).fetchone():  # 새로 만들면 지운 흔적까지 사라짐
            raise RuntimeError("감사 기록의 표가 사라짐. 누가 지웠는지 확인")
        db.executescript(AUDIT)

    def add(
        self, run_id: str, actor: str, action: str, target: str,
        result: str, approved_by: str = "",
    ) -> None:
        self.db.execute("BEGIN IMMEDIATE")  # 두 프로그램이 함께 써도 한 줄씩
        try:
            last = self.db.execute(
                "SELECT hash FROM audit ORDER BY id DESC LIMIT 1"
            ).fetchone()
            row = [
                self.now().isoformat(), run_id, actor, action, target,
                result, approved_by, last["hash"] if last else "",
            ]
            self.db.execute(
                """INSERT INTO audit (at, run_id, actor, action, target,
                result, approved_by, previous, hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [*row, digest(row)],
            )
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def rows(self) -> list[sqlite3.Row]:
        return self.db.execute("SELECT * FROM audit ORDER BY id").fetchall()

    def broken(self) -> int:
        """앞뒤가 맞지 않는 첫 줄의 번호. 모두 맞으면 0."""
        previous = ""
        for number, row in enumerate(self.rows(), start=1):
            values = list(row)[1:-1]  # 번호와 해시를 뺀 값
            wrong = row["hash"] != digest(values)
            if row["id"] != number or wrong or row["previous"] != previous:
                return number
            previous = row["hash"]
        return 0


def digest(values: Sequence[str]) -> str:
    text = json.dumps(list(values), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def open_audit(path: str | Path = "audit.db") -> AuditLog:
    """추적과 다른 파일. 회사에서는 에이전트가 못 고치는 곳에 둔다."""
    return AuditLog(sqlite3.connect(path))


# 무엇에 한 일인지 식별값만 적는다. 글의 내용은 넣지 않는다
Target = Callable[[ToolCall, RunState], str]


def nobody(call: ToolCall, state: RunState) -> str:
    return ""


def with_audit(
    inner: Dispatch,
    log: AuditLog,
    tools: Sequence[Tool],
    actor: str,
    target: Target,
    approver: Target = nobody,
) -> Dispatch:
    """바꾸는 도구마다 하기 전과 한 뒤를 적는다. 못 적으면 하지 않는다."""
    writes = {tool.name for tool in tools if tool.effect == "write"}

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        if call.name not in writes:
            return await inner(call, state)
        what = [state.meta["run_id"], actor, call.name, target(call, state)]
        log.add(*what, "시작")
        try:
            result = await inner(call, state)
        except StopRun as stop:
            log.add(*what, f"멈춤({stop.reason})")
            raise
        done = "거절이나 오류" if result.is_error else "함"
        log.add(*what, done, approver(call, state))
        return result

    return dispatch


def tidy(
    db: sqlite3.Connection, days: int, now: Callable = utc_now
) -> int:
    """기간이 지난 추적과 실행 상태를 지운다. 감사 기록은 두고 간다."""
    limit = (now() - timedelta(days=days)).isoformat()
    db.execute("PRAGMA secure_delete = ON")  # 지운 자리도 덮어씀
    tables = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )}
    if "spans" not in tables:
        return 0
    old = """SELECT run_id FROM spans GROUP BY run_id
        HAVING max(ended_at) < ?"""
    with db:
        if "runs" in tables:
            db.execute(f"DELETE FROM runs WHERE run_id IN ({old})", [limit])
        if "approvals" in tables:  # 누가 승인했는지는 남김
            db.execute(
                """UPDATE approvals SET args = '{}', note = '',
                reason = '보관 기간이 지나 지움' WHERE expires_at < ?""",
                [limit],
            )
        return db.execute(
            f"DELETE FROM spans WHERE run_id IN ({old})", [limit]
        ).rowcount


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["show", "audit", "tidy"])
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("--days", type=int, default=30)
    args = parser.parse_args()
    db = open_agent_db()
    db.execute(SPANS)
    if args.command == "tidy":
        print(f"추적 {tidy(db, args.days)}줄을 지움")
    elif args.command == "audit":
        try:
            log = open_audit()
        except RuntimeError as error:
            raise SystemExit(str(error))
        rows = log.rows()
        for row in rows:
            by = f" 승인 {row['approved_by']}" if row["approved_by"] else ""
            print(
                f"{row['id']:>3} {row['at'][:19]} {row['actor']} "
                f"{row['action']} {row['target']}: {row['result']}{by}"
            )
        wrong = log.broken()
        good = f"{len(rows)}줄의 해시가 모두 맞음" if rows else "기록 없음"
        print(f"{wrong}번 줄부터 어긋남" if wrong else good)
    else:
        names = [args.run_id] if args.run_id else [
            row["run_id"] for row in db.execute(
                "SELECT run_id FROM spans GROUP BY run_id ORDER BY min(id)"
            )
        ]
        print("\n\n".join(show_run(db, name) for name in names))


if __name__ == "__main__":
    main()
