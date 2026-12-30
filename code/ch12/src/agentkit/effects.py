"""한 번만 실행하기: 보내기 전에 적고, 끊기면 확인하고, 되돌린다."""

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, NoReturn

from pydantic import BaseModel, Json

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch, StopRun
from agentkit.state import RunState
from agentkit.tools import ToolResult, failed

TABLE = """
CREATE TABLE IF NOT EXISTS steps (
    key TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    args TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'started',
    result TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
)"""

# 실행 중인 일의 멱등성 키. 도구가 읽어 받는 쪽에 함께 보낸다
idempotency_key: ContextVar[str] = ContextVar("idempotency_key")


def need_key() -> str:
    """키가 필요한 도구가 부른다. 정한 키가 없으면 보내지 않고 멈춘다."""
    try:
        return idempotency_key.get()
    except LookupError:
        raise RuntimeError("멱등성 키 없이 부름. KEYS를 확인") from None


class NoAnswer(Exception):
    """실행됐는지 알 수 없다. retry가 False면 다시 보내도 소용없다."""

    def __init__(self, retry: bool = True):
        super().__init__(retry)
        self.retry = retry


class Step(BaseModel):
    key: str
    run_id: str
    args: Json[dict[str, Any]]
    # started(끝을 모름), check(끝을 몰라 사람에게 확인을 부탁함),
    # done, refused(실행되지 않음), undone(되돌림),
    # stuck(되돌리지 못해 사람이 봐야 함)
    status: str
    result: str
    note: str  # 사람이 끝냈으면 누가, 언제, 왜


# 업무에서 가져온 키를 만든다. 모델의 요청 번호는 쓰지 않는다
KeyOf = Callable[[ToolCall, RunState], str]
# 받는 쪽에 키로 물어, 실행됐으면 그 결과를, 아니면 None을 준다
Find = Callable[[str], Awaitable[str | None]]


UNKNOWN = ("started", "check")


class StepLog:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.execute(TABLE)

    def steps(self, where: str = "1", *values: Any) -> list[Step]:
        rows = self.db.execute(
            f"SELECT * FROM steps WHERE {where} ORDER BY rowid", values
        )
        return [Step.model_validate(dict(row)) for row in rows]

    def get(self, key: str) -> Step | None:
        found = self.steps("key = ?", key)
        return found[0] if found else None

    def start(self, key: str, call: ToolCall, run_id: str) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO steps (key, run_id, args) VALUES (?, ?, ?)",
                [key, run_id, same_args(call)],
            )

    def finish(self, key: str, status: str, result: str) -> None:
        with self.db:
            self.db.execute(
                "UPDATE steps SET status = ?, result = ? WHERE key = ?",
                [status, result, key],
            )

    def sign(self, key: str, by: str, why: str) -> None:
        """사람이 정한 일에 누가, 언제, 왜를 남긴다."""
        with self.db:
            self.db.execute(
                "UPDATE steps SET note = ? WHERE key = ?",
                [signed(by, why), key],
            )

    def close_unsent(self, key: str, by: str, why: str) -> bool:
        """사람이 확인할 일만, 보내지 않은 것으로 끝낸다."""
        with self.db:
            return self.db.execute(
                """UPDATE steps SET status = 'refused', result = ?, note = ?
                WHERE key = ? AND status = 'check'""",
                [
                    "사람이 확인함. 보내지 않은 것으로 끝냄",
                    signed(by, why), key,
                ],
            ).rowcount == 1


def signed(by: str, why: str) -> str:
    return f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC, {by}: {why}"


def same_args(call: ToolCall) -> str:
    """모델이 숫자를 글자로 보내도 같은 요청으로 본다."""
    args = {name: str(value) for name, value in call.args.items()}
    return json.dumps(args, ensure_ascii=False, sort_keys=True)


def run_once(
    inner: Dispatch, log: StepLog, keys: Mapping[str, KeyOf], find: Find,
    tries: int = 3, pause: float = 0.1,
) -> Dispatch:
    """keys에 적은 도구는 같은 일을 한 번만 실행한다."""

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        if call.name not in keys:
            return await inner(call, state)
        key = keys[call.name](call, state)
        step = log.get(key)
        if step is None:
            log.start(key, call, state.meta["run_id"])  # 보내기 전에 적음
        elif step.args != json.loads(same_args(call)):
            return failed(f"{key}은(는) 이미 다른 내용으로 실행함")
        elif step.status not in UNKNOWN:
            # 끝난 일은 다시 보내지 않고 적어 둔 결과를 줌
            text = step.result
            if step.status in ("undone", "stuck"):
                text = f"취소하기로 한 일: {text}"
            return ToolResult(text=text, is_error=step.status != "done")
        result = await send(call, state, key, check_first=step is not None)
        log.finish(key, "refused" if result.is_error else "done", result.text)
        return result

    async def send(
        call: ToolCall, state: RunState, key: str, check_first: bool
    ) -> ToolResult:
        token = idempotency_key.set(key)
        try:
            for turn in range(tries):
                if check_first and (done := await find(key)):
                    return ToolResult(text=done)
                try:
                    result = await inner(call, state)
                    if not (result.is_error and check_first):
                        return result
                    break  # 거절돼도 앞의 요청이 늦게 처리될 수 있음
                except NoAnswer as lost:
                    if not lost.retry:
                        break
                    check_first = True
                    await asyncio.sleep(pause * 2 ** turn)
            if done := await find(key):
                return ToolResult(text=done)
        except NoAnswer:
            pass  # 확인하는 요청에도 답이 없음
        finally:
            idempotency_key.reset(token)  # 다른 도구가 쓰지 않게
        ask_person(log, key)

    return dispatch


def ask_person(log: StepLog, key: str) -> NoReturn:
    """사람이 볼 목록에 남기고 멈춘다."""
    log.finish(key, "check", "")
    raise StopRun("check_needed", f"{key}: 받는 쪽에 확인 필요")


def resume_started(
    inner: Dispatch, log: StepLog, keys: Mapping[str, KeyOf], find: Find,
    gate: Dispatch, still_ok: Callable[[ToolCall, RunState], bool],
) -> Dispatch:
    """이미 시작한 일은 정책과 승인보다 먼저 끝을 확인한다."""

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        key = keys[call.name](call, state) if call.name in keys else ""
        step = log.get(key)
        if step is None:
            return await gate(call, state)  # 정책 검사와 승인부터
        if step.status in UNKNOWN and not still_ok(call, state):
            # 그사이 사정이 바뀜. 확인만 하고 새로 보내지는 않음
            try:
                done = await find(key)
            except NoAnswer:
                done = None
            if done is None:
                ask_person(log, key)
            log.finish(key, "done", done)  # 아래는 적은 결과만 돌려줌
        return await inner(call, state)

    return dispatch


async def undo_all(
    log: StepLog, run_id: str, undo: Callable[[Step], Awaitable[bool]]
) -> list[Step]:
    """끝난 일을 나중 것부터 되돌린다. 되돌리지 못한 일을 돌려준다."""
    for step in reversed(log.steps("run_id = ?", run_id)):
        if step.status in ("done", "stuck"):  # 못 되돌린 일은 다시 해 봄
            try:
                undone = await undo(step)
            except NoAnswer:
                undone = False
            status = "undone" if undone else "stuck"
            log.finish(step.key, status, step.result)
    return log.steps("run_id = ? AND status = 'stuck'", run_id)
