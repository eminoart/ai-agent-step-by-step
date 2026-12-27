"""상한과 멈춤 스위치: 지켜보는 사람이 없어도 실행이 멈추게 한다.

다른 터미널에서 멈추기:
  uv run python -m agentkit.limits stop --by 사번 --why 까닭
  uv run python -m agentkit.limits go --by 사번 --why 까닭
"""

import argparse
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass

from agentkit.llm import ToolCall, cost_usd
from agentkit.loop import Dispatch, StopRun, Watch
from agentkit.state import RunState
from agentkit.store import open_agent_db
from agentkit.tools import ToolResult
from agentkit.tracing import open_audit

TABLES = """
CREATE TABLE IF NOT EXISTS spend (
    run_id TEXT PRIMARY KEY,
    group_id TEXT NOT NULL,
    dollars REAL NOT NULL,
    seconds REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS switch (
    id INTEGER PRIMARY KEY,
    stopped INTEGER NOT NULL,
    by TEXT NOT NULL,
    why TEXT NOT NULL
);"""


@dataclass(frozen=True)
class Cap:
    """넘으면 멈출 돈과 시간."""

    dollars: float
    seconds: float


class Meter:
    """실행마다 쓴 돈과 시간을 적는다. 껐다 켜도 합계가 남는다."""

    def __init__(
        self,
        db: sqlite3.Connection,
        group: str,  # 합계를 낼 묶음. 하룻밤이면 그날의 날짜
        model: str,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.db, self.group = db, group
        self.model, self.clock = model, clock
        db.executescript(TABLES)

    def watcher(self, also: Watch | None = None) -> Watch:
        """실행마다 새로 만든다. 한 걸음이 끝날 때마다 적는다."""
        last = self.clock()

        def watch(state: RunState) -> None:
            nonlocal last
            now = self.clock()
            self.add(state, now - last)
            last = now
            if also:
                also(state)

        return watch

    def add(self, state: RunState, seconds: float) -> None:
        # 돈은 실행의 누적값이라 덮어쓰고, 시간은 더함
        dollars = cost_usd(state.usage, self.model)
        with self.db:
            self.db.execute(
                """INSERT INTO spend VALUES (?, ?, ?, ?)
                ON CONFLICT (run_id) DO UPDATE SET
                dollars = excluded.dollars,
                seconds = seconds + excluded.seconds""",
                [state.meta["run_id"], self.group, dollars, seconds],
            )

    def run(self, run_id: str) -> Cap:
        return self._sum("run_id = ?", run_id)

    def total(self) -> Cap:
        return self._sum("group_id = ?", self.group)

    def _sum(self, where: str, value: str) -> Cap:
        row = self.db.execute(
            f"""SELECT coalesce(sum(dollars), 0), coalesce(sum(seconds), 0)
            FROM spend WHERE {where}""", [value],
        ).fetchone()
        return Cap(*row)


class Switch:
    """사람이 켜는 멈춤 스위치. 마지막 줄이 지금 상태다."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.executescript(TABLES)

    def set(self, stopped: bool, by: str, why: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO switch (stopped, by, why) VALUES (?, ?, ?)",
                [stopped, by, why],
            )

    def reason(self) -> str:
        """멈춰야 하면 까닭을, 아니면 빈 글을 돌려준다."""
        row = self.db.execute(
            "SELECT stopped, by, why FROM switch ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return f"{row[1]}: {row[2]}" if row and row[0] else ""


@dataclass(frozen=True)
class Guard:
    """도구를 실행하기 전과 새 실행을 시작하기 전에 확인한다."""

    switch: Switch
    meter: Meter
    per_run: Cap
    total: Cap

    def check(self, run_id: str = "") -> None:
        """멈출 까닭이 있으면 StopRun을 낸다."""
        if why := self.switch.reason():
            raise StopRun("stop_switch", why)
        self._compare("run_budget", self.meter.run(run_id), self.per_run)
        self._compare("total_budget", self.meter.total(), self.total)

    def _compare(self, reason: str, used: Cap, cap: Cap) -> None:
        if used.dollars >= cap.dollars:
            raise StopRun(
                reason, f"쓴 돈 ${used.dollars:.4f}, 상한 ${cap.dollars}"
            )
        if used.seconds >= cap.seconds:
            raise StopRun(
                reason,
                f"걸린 시간 {used.seconds:.0f}초, 상한 {cap.seconds:.0f}초",
            )


def with_limits(inner: Dispatch, guard: Guard) -> Dispatch:
    """확인을 지나야 안쪽으로 간다. 멈춘 요청은 pending에 남는다."""

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        guard.check(state.meta["run_id"])
        return await inner(call, state)

    return dispatch


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["stop", "go", "show"])
    parser.add_argument("--by", help="멈추거나 푸는 사람의 사번")
    parser.add_argument("--why", help="까닭. 개인정보는 적지 않는다")
    args = parser.parse_args()
    switch = Switch(open_agent_db())
    if args.command != "show":
        if not (args.by and args.why):
            raise SystemExit("--by 사번과 --why 까닭을 함께 적기")
        switch.set(args.command == "stop", args.by, args.why)
        open_audit().add("-", args.by, args.command, "멈춤 스위치", "함")
    why = switch.reason()
    print(f"멈춤 켜짐({why})" if why else "멈춤 꺼짐. 실행할 수 있음")


if __name__ == "__main__":
    main()
