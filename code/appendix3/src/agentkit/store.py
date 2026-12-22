"""실행 상태 저장: 프로그램을 꺼도 나중에 이어 할 수 있게 한다."""

import sqlite3
from pathlib import Path

from agentkit.loop import Watch
from agentkit.state import RunState

TABLE = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    state TEXT NOT NULL
)"""


def open_agent_db(path: str | Path = "agent.db") -> sqlite3.Connection:
    """실행 상태와 승인 기록을 담는다. 업무 데이터베이스와는 따로."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


class RunStore:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.execute(TABLE)

    def save(self, state: RunState) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?, ?)",
                [
                    state.meta["run_id"], state.status,
                    state.model_dump_json(),
                ],
            )

    def load(self, run_id: str) -> RunState:
        row = self.db.execute(
            "SELECT state FROM runs WHERE run_id = ?", [run_id]
        ).fetchone()
        if row is None:
            raise LookupError(f"저장한 실행이 없음: {run_id}")
        return RunState.model_validate_json(row["state"])

    def watcher(self, also: Watch | None = None) -> Watch:
        """한 걸음마다 저장하는 watch. also는 저장한 뒤에 부른다."""

        def watch(state: RunState) -> None:
            self.save(state)
            if also:
                also(state)

        return watch
