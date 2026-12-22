"""스프링 서버의 환불을 6장의 승인과 8장의 run_once를 거쳐 부른다."""

import argparse
import asyncio
import json
import os
import secrets
from pathlib import Path
from sqlite3 import Connection

from agentkit.approval import ApprovalDesk, approval_by
from agentkit.effects import (
    KeyOf, NoAnswer, StepLog, resume_started, run_once,
)
from agentkit.fake import ScriptedLLM
from agentkit.llm import LLM
from agentkit.loop import (
    Dispatch, StopRun, Watch, make_dispatch, run_agent,
)
from agentkit.mcp_client import mcp_tools
from agentkit.policy import with_policy
from agentkit.redact import with_redaction
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import Tool
from faulty import faulty
from langs import spring
from mulpure.db import connect
from mulpure.tasks.refund_policy import refund_policy
from mulpure.tasks.refunds import new_refund, refund_tools, reset
from mulpure.tasks.stock import show_step
from remote import KEY, with_key, with_remote

EFFECTS = {
    "refund": "write", "find_refund": "read", "list_refunds": "read",
}
# 신청 하나에 환불은 한 번. 모델이 몇 번 요청해도 같은 키다
KEYS: dict[str, KeyOf] = {
    "refund": lambda call, state: f"refund/{state.meta['request_id']}",
}
# 가짜 모델이 요청할 것. 장치만 본다
ASK = {
    "R-01": {"quantity": 2, "reason": "변심", "amount": 78000},
    "R-02": {"quantity": 4, "reason": "변심", "amount": 30000},
    "R-08": {"quantity": 2, "reason": "변심", "amount": 20000},
}


def refund_dispatch(
    tools: list[Tool], find_tool: Tool, db: Connection,
    desk: ApprovalDesk, log: StepLog,
) -> Dispatch:
    """정책 검사 -> 승인 -> 결과 가림 -> 중복 방지 -> 스프링 서버."""

    async def find(key: str) -> str | None:
        try:
            result = await find_tool.run({KEY: key})
        except StopRun:
            raise NoAnswer() from None  # 물어봐도 답이 없음
        if result.is_error:
            raise NoAnswer(retry=False)
        answer = json.loads(result.text)
        return answer["result"] if answer["found"] else None

    policy = refund_policy(db)
    inner = with_redaction(
        run_once(make_dispatch(tools), log, KEYS, find)
    )
    gate = with_policy(inner, tools, policy, approval_by(desk, inner))
    return resume_started(
        inner, log, KEYS, find, gate,
        still_ok=lambda call, state: policy.check(call, state).kind != "deny",
    )


async def process_refund(
    state: RunState, llm: LLM, url: str, token: str, db: Connection,
    agent_db: Connection, watch: Watch, timeout: float = 30,
) -> RunState:
    """새 실행이든 저장했던 실행이든 멈출 때까지 진행한다."""

    async def work(remote: list[Tool]) -> None:
        by_name = {tool.name: tool for tool in remote}
        # 모델에게는 6장의 조회 도구와 환불만 보인다
        tools = [*refund_tools(db)[:2], with_key(by_name["refund"])]
        dispatch = refund_dispatch(
            tools, by_name["find_refund"], db,
            ApprovalDesk(agent_db), StepLog(agent_db))
        await run_agent(state, llm, tools, dispatch, watch=watch)

    return await with_remote(
        state, url, EFFECTS, work, watch,
        token=sender(token), timeout=timeout)


def sender(token: str):
    """요청마다 Authorization 헤더에 붙일 토큰."""

    async def get() -> str:
        return token

    return get


async def server_refunds(url: str, token: str) -> list[dict]:
    """서버가 실제로 환불한 기록."""
    async with mcp_tools(url, EFFECTS, token=sender(token)) as tools:
        listing = next(t for t in tools if t.name == "list_refunds")
        return json.loads((await listing.run({})).text)


def refund_server(token: str, path: Path, *args: str):
    """환불 도구를 켠 스프링 서버. 기록은 path.mv.db에 남는다."""
    env = {**os.environ, "REFUND_TOKEN": token,
           "REFUND_DB": str(path.resolve())}
    return spring(env, "--spring.profiles.active=refund", *args)


def fake_model(state: RunState) -> ScriptedLLM:
    request_id = state.meta["request_id"]
    turns = [[("refund", {"request_id": request_id, **ASK[request_id]})],
             "결론: 처리를 마침"]
    return ScriptedLLM(*turns[state.model_calls:])


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["reset", "start", "resume", "refunds"])
    parser.add_argument(
        "request_id", nargs="?", default="R-01", choices=ASK)
    parser.add_argument(
        "--lose", choices=["cut", "late"],
        help="서버가 환불한 뒤 답을 끊거나(cut) 늦게 보냄(late)")
    args = parser.parse_args()
    if args.command == "reset" or not Path("mulpure.db").exists():
        Path("refunds.mv.db").unlink(missing_ok=True)
        reset()
    if args.command == "reset":
        return
    db, agent_db = connect("mulpure.db"), open_agent_db()
    store = RunStore(agent_db)
    state = new_refund(args.request_id)
    if args.command == "resume":
        state = store.load(state.meta["run_id"])
    token = secrets.token_hex(32)  # 띄울 때마다 새로 만드는 전용 토큰
    with refund_server(token, Path("refunds")) as url:
        if args.command != "refunds" and state.status != "done":
            faults = [args.lose] if args.lose else []
            async with faulty(url, faults, wait=8) as (address, _):
                await process_refund(
                    state, fake_model(state), address, token, db, agent_db,
                    store.watcher(show_step), timeout=5)
            print(f"[실행] {state.status} {state.note}")
        # 모델의 말이 아니라 서버의 기록으로 끝맺음
        for row in await server_refunds(url, token):
            print(f"[서버 기록] {row['requestId']}: {row['amount']:,}원")


if __name__ == "__main__":
    asyncio.run(main())
