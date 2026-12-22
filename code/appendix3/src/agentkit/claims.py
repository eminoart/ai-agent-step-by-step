"""실행 하나는 한 작업자만 이어 하게 하는 표시."""

import os
import secrets
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta

from agentkit.approval import utc_now
from agentkit.loop import Watch
from agentkit.state import RunState

TABLE = """
CREATE TABLE IF NOT EXISTS claims (
    run_id TEXT PRIMARY KEY,
    worker TEXT NOT NULL,
    until TEXT NOT NULL,
    tries INTEGER NOT NULL DEFAULT 1
)"""
MAX_TRIES = 3  # 이어서 이만큼 실패하면 사람이 볼 때까지 멈춤


class LostClaim(Exception):
    """기한이 지나 다른 작업자가 잡았음. 더 진행하지 않는다."""


class Claims:
    def __init__(
        self,
        db: sqlite3.Connection,
        now: Callable[[], datetime] = utc_now,
        hold: timedelta = timedelta(minutes=5),
    ):
        self.db = db
        self.worker = f"{os.getpid()}-{secrets.token_hex(4)}"
        self.now = now
        # 한 걸음(모델 호출은 60초까지)보다 넉넉히 길게
        self.hold = hold
        db.execute(TABLE)

    def take(self, run_id: str) -> bool:
        """비었거나 기한이 지난 실행을 잡으면 True. 하나만 성공한다."""
        now = self.now()
        until = (now + self.hold).isoformat()
        with self.db:
            return self.db.execute(
                """INSERT INTO claims (run_id, worker, until) VALUES (?, ?, ?)
                ON CONFLICT (run_id) DO UPDATE
                SET worker = excluded.worker, until = excluded.until,
                    tries = claims.tries + 1
                WHERE claims.until <= ? AND claims.tries < ?""",
                [run_id, self.worker, until, now.isoformat(), MAX_TRIES],
            ).rowcount == 1

    def renew(self, run_id: str) -> None:
        """기한을 늘린다. 이미 다른 작업자의 것이면 LostClaim."""
        until = (self.now() + self.hold).isoformat()
        with self.db:
            mine = self.db.execute(
                "UPDATE claims SET until = ? WHERE run_id = ? AND worker = ?",
                [until, run_id, self.worker],
            ).rowcount == 1
        if not mine:
            raise LostClaim(run_id)

    def watcher(self, run_id: str, also: Watch) -> Watch:
        """걸음마다 기한을 늘린다. 남의 것이 됐으면 also도 부르지 않는다."""

        def watch(state: RunState) -> None:
            self.renew(run_id)
            also(state)

        return watch

    def release(self, run_id: str) -> None:
        with self.db:
            self.db.execute(
                "DELETE FROM claims WHERE run_id = ? AND worker = ?",
                [run_id, self.worker],
            )

    def stuck(self, run_id: str) -> bool:
        """이어서 실패해 더는 아무도 잡지 않는 실행인가."""
        return self.db.execute(
            "SELECT 1 FROM claims WHERE run_id = ? AND tries >= ?"
            " AND until <= ?",
            [run_id, MAX_TRIES, self.now().isoformat()],
        ).fetchone() is not None

    def retry(self) -> None:
        """사람이 원인을 고친 뒤, 실패해 멈춘 실행도 다시 잡게 한다."""
        with self.db:
            self.db.execute(
                "DELETE FROM claims WHERE tries >= ? AND until <= ?",
                [MAX_TRIES, self.now().isoformat()],
            )
