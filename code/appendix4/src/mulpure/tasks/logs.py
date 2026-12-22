"""부록 4: 5만 행의 시스템 기록에서 찾아 답하기."""

import argparse
import asyncio
import sqlite3
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from sqlite3 import Connection
from typing import Annotated, Literal

from pydantic import Field

import mulpure
from agentkit.llm import LLM, ToolCall, cost_usd
from agentkit.loop import (
    Dispatch, Limits, StopRun, Watch, make_dispatch, run_agent
)
from agentkit.recorder import ask_llm
from agentkit.state import RunState
from agentkit.tools import Tool, ToolError, ToolResult, tool
from mulpure.event_log import STORES, open_log

SYSTEM = f"""\
너는 생활용품 회사 물푸레살림의 운영 담당자를 도와 시스템 기록을 찾는다.
지금은 {mulpure.NOW:%Y-%m-%d %H:%M}이고, 기록은 12월 7일 0시부터 있다.
- 기록 한 행은 시각, 종류, 매장, 상태, 오류 코드, 계정이다.
- 도구로 확인한 것만 답한다. 짐작하지 않는다.
짧게 설명하고, 마지막 줄에 '답: '과 물은 값만 쉼표로 이어 적는다.
시각은 '12-13 21:40', 건수는 '123건', 매장은 이름,
계정은 'u-0123'으로 적는다.
찾아보니 해당하는 것이 없으면 '답: 해당 없음'으로,
끝까지 확인할 수 없었으면 '답: 확인 못 함'으로 적는다."""

MAX_ROWS = 50
# 자르지 않는 도구도 이보다 많은 행은 오류로 돌려준다(약 9만 토큰)
TOO_BIG = 3000
MAX_INPUT = 200_000  # 실행 하나가 보낸 토큰의 합. 넘으면 멈춘다
MAX_COUNT = 100_000  # 맞는 행의 상한. 넘으면 기간을 좁히게 한다
MAX_SECONDS = 2.0  # 조회 하나의 시간


@dataclass(frozen=True)
class Shape:
    """도구가 결과를 돌려주는 방식."""

    max_rows: int | None = MAX_ROWS
    tells_cut: bool = True  # 잘렸다고 말하는가
    counts: bool = True  # 집계 도구, 빠진 행 수, 좁히는 방법
    streaks: bool = False  # 잇달아 실패한 로그인을 세는 도구


FULL = Shape()  # 완성본

When = Annotated[str, Field(
    description="'2026-12-13 21:40' 모양",
    pattern=r"^2026-\d\d-\d\d \d\d:\d\d$",
)]
Kind = Literal["결제", "재고 조회", "주문 조회", "로그인"]
Group = Literal["매장", "종류", "오류 코드", "계정", "1시간", "10분"]
# 모델이 고른 말을 우리가 적어 둔 SQL 조각으로만 바꾼다
GROUPS = {
    "매장": "store", "종류": "kind", "오류 코드": "code",
    "계정": "account", "1시간": "substr(at, 1, 13) || ':00'",
    "10분": "substr(at, 1, 15) || '0'",
}
COLUMNS = "at, kind, store, status, code, account"


def log_tools(db: Connection, shape: Shape = FULL) -> list[Tool]:
    def matching(start, end, kind, store, status, code, account):
        """조건을 WHERE로. 값은 모두 자리표시자로 넘긴다."""
        if store and store not in [*STORES, "본사"]:
            raise ToolError(f"없는 매장. 있는 매장: {', '.join(STORES)}")
        if not (real_time(start) and real_time(end)):
            raise ToolError("달력에 없는 날짜나 시각")
        if end <= start:
            raise ToolError("end는 start보다 뒤여야 함")
        where, values = "at >= ? AND at < ?", [start, end]
        wanted = {"kind": kind, "store": store, "status": status,
                  "code": code, "account": account}
        for column, value in wanted.items():
            if value:
                where += f" AND {column} = ?"
                values.append(value)
        return where, values

    @tool(effect="read")
    def find_events(
        start: When, end: When, kind: Kind | None = None,
        store: str = "", status: Literal["정상", "오류"] | None = None,
        code: str = "", account: str = "",
    ) -> dict:
        """조건에 맞는 기록을 시각 순서로 본다. end 시각은 넣지 않는다."""
        where, values = matching(
            start, end, kind, store, status, code, account
        )
        most = shape.max_rows or TOO_BIG
        found = limited(
            db, f"SELECT {COLUMNS} FROM events WHERE {where}"
            " ORDER BY at, event_id LIMIT ?", [*values, most + 1],
        )  # 한 행만 더 읽어 보면 잘릴지 안다
        matched = len(found)
        if matched > most:
            matched = count_rows(db, where, values)
        return cut(found, matched, shape)

    @tool(effect="read")
    def count_events(
        group_by: Group, start: When, end: When, kind: Kind | None = None,
        store: str = "", status: Literal["정상", "오류"] | None = None,
        code: str = "", account: str = "",
    ) -> dict:
        """조건에 맞는 기록을 묶음마다 센다. 0건인 묶음은 나오지 않는다.

        건수만 안다. 앞뒤 순서는 find_events로 확인한다.
        """
        where, values = matching(
            start, end, kind, store, status, code, account
        )
        count_rows(db, where, values)  # 너무 넓은 조회는 여기서 막힘
        by_time = group_by in ("1시간", "10분")
        order = "1" if by_time else "2 DESC, 1"
        groups = limited(
            db, f"SELECT {GROUPS[group_by]}, count(*) FROM events"
            f" WHERE {where} GROUP BY 1 ORDER BY {order}", values,
        )
        result = {"total": sum(count for _, count in groups),
                  "groups": [f"{name}: {count}건"
                             for name, count in groups[:MAX_ROWS]]}
        if len(groups) > MAX_ROWS:
            result["note"] = (f"묶음 {len(groups) - MAX_ROWS}개가 빠짐. "
                              "기간을 좁히거나 더 크게 묶기")
        return result

    @tool(effect="read")
    def find_login_streaks(start: When, end: When, least: int) -> dict:
        """least번 이상 잇달아 실패하고 그다음에 성공한 계정을 찾는다."""
        where, values = matching(start, end, "로그인", "", None, "", "")
        count_rows(db, where, values)
        logins = limited(
            db, f"SELECT at, account, status FROM events WHERE {where}"
            " ORDER BY at, event_id", values,
        )
        found = streaks(logins, least)
        return {"total": len(found), "accounts": found[:MAX_ROWS]}

    tools = [find_events]
    if shape.counts:
        tools.append(count_events)
    if shape.streaks:
        tools.append(find_login_streaks)
    return tools


def real_time(text: str) -> bool:
    """'2026-02-30 00:00'처럼 모양만 맞는 값을 거른다."""
    try:
        datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return False
    return True


def limited(db: Connection, sql: str, values: list) -> list:
    """정한 시간을 넘기면 조회를 끊는다."""
    end = time.monotonic() + MAX_SECONDS
    db.set_progress_handler(lambda: time.monotonic() > end, 10_000)
    try:
        return db.execute(sql, values).fetchall()
    except sqlite3.OperationalError as error:
        if "interrupted" not in str(error):
            raise
        raise ToolError("조회가 너무 오래 걸림. 기간을 좁히기") from error
    finally:
        db.set_progress_handler(None, 0)


def count_rows(db: Connection, where: str, values: list) -> int:
    """맞는 행을 센다. 세는 일에도 상한을 둔다."""
    [[count]] = limited(
        db, f"SELECT count(*) FROM (SELECT 1 FROM events WHERE {where}"
        " LIMIT ?)", [*values, MAX_COUNT + 1],
    )
    if count > MAX_COUNT:
        raise ToolError(f"맞는 행이 {MAX_COUNT}행을 넘음. 기간을 좁히기")
    return count


def streaks(logins: Iterable, least: int) -> list[str]:
    """계정마다 잇달아 실패한 수를 센다. 성공하면 0으로 되돌린다."""
    failures: Counter[str] = Counter()
    found = []
    for at, account, status in logins:
        if status == "오류":
            failures[account] += 1
            continue
        if failures[account] >= least:
            found.append(f"{account}: {failures[account]}번 실패, "
                         f"{at[:16]}에 성공")
        failures[account] = 0
    return found


def cut(found: list, matched: int, shape: Shape) -> dict:
    """보낼 만큼만 자르고, 얼마나 빠졌는지와 다음에 할 일을 적는다."""
    if shape.max_rows is None and matched > TOO_BIG:
        raise ToolError(f"{matched}행은 너무 많아 보내지 못함")
    rows = found[:shape.max_rows]
    result = {"columns": "시각, 종류, 매장, 상태, 오류 코드, 계정",
              "rows": [", ".join(row) for row in rows]}
    missing = matched - len(rows)
    if missing and shape.counts:
        result["matched"] = matched
        result["note"] = (
            f"앞의 {len(rows)}행만 보냄. {missing}행이 빠짐. 이 행들로 세지 "
            "말고 count_events로 세거나, 기간을 좁혀 다시 찾기"
        )
    elif missing and shape.tells_cut:
        result["note"] = f"행이 더 있지만 앞의 {len(rows)}행에서 자름"
    return result


async def answer_logs(
    question: str, llm: LLM, db: Connection, shape: Shape = FULL,
    watch: Watch | None = None,
) -> RunState:
    tools = log_tools(db, shape)
    return await run_agent(
        RunState.start(SYSTEM, question), llm, tools,
        dispatch=with_token_limit(make_dispatch(tools)),
        limits=Limits(max_model_calls=12), watch=watch,
    )


def with_token_limit(inner: Dispatch) -> Dispatch:
    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        if state.usage.input >= MAX_INPUT:
            raise StopRun("token_limit", f"입력 {state.usage.input}토큰")
        return await inner(call, state)

    return dispatch


def show_step(state: RunState) -> None:
    """방금 더해진 메시지 하나를 보여 준다."""
    last = state.messages[-1]
    if state.status not in ("running", "done"):
        print(f"[멈춤] {state.status}: {state.note}")
    elif last.role == "tool":
        mark = "오류" if last.is_error else "결과"
        print(f"  [{mark}] {last.text[:300]}")
    elif last.calls:
        for call in last.calls:
            print(f"[모델이 요청] {call.name} {call.args}")
    else:
        print(f"[답]\n{last.text}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    llm = ask_llm("recordings/appendix4-ask.jsonl", args.question, args.live)
    state = await answer_logs(
        args.question, llm, open_log(), watch=show_step
    )
    dollars = cost_usd(state.usage, llm.model)
    print(f"\n모델 호출 {state.model_calls}번, ${dollars:.5f}")


if __name__ == "__main__":
    asyncio.run(main())
