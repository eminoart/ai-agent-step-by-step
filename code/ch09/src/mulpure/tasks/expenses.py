"""9장: 카드 내역, 영수증, 출장 신청, 규정을 대조해 판정을 적기."""

import argparse
import asyncio
import re
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated, Literal

from pydantic import BaseModel, Field

import mulpure
from agentkit.llm import Message
from agentkit.loop import make_dispatch
from agentkit.recorder import ask_llm
from agentkit.redact import with_redaction
from agentkit.state import RunState
from agentkit.team import Job, Team
from agentkit.tools import Tool, ToolError, tool
from mulpure.db import connect, fresh_db
from mulpure.expense_rules import settle

RULES = Path(mulpure.__file__).parent / "data" / "expense_rules.md"

COMMON = f"""\
너는 물푸레살림 재무팀을 도와 경비 묶음을 대조한다.
영수증은 사진을 글로 옮긴 것이다. 지급은 하지 않고 판정만 기록한다.

{RULES.read_text(encoding="utf-8")}
"""

CHECK = COMMON + """\
이 순서로 한다.
1. list_charges로 항목과 출장 신청을 본다.
2. read_receipts로 맡은 항목의 영수증을 모두 읽는다.
3. record_findings로 모든 항목의 판정을 기록한다. 문제가 없으면 정상이다.
4. list_findings로 기록을 모아 보고, 승인번호가 같은 항목끼리, 같은 직원이
   같은 날 같은 가게에서 쓴 항목끼리 묶어 합계와 함께 글로 적는다.
5. 판정이 달라지면 record_findings로 고쳐 기록한다.
끝나면 문제 있는 항목만 짧게 알린다."""

LEAD = COMMON + """\
너는 조율 담당이다. 이 순서로 한다.
1. list_charges로 항목과 출장 신청을 본다.
2. assign으로 모든 항목을 작업자들에게 나눠 맡긴다. 한 사람에 5~8개가 알맞다.
   작업자는 맡은 항목의 영수증만 읽고 판정을 기록하며, 다른 항목은 못 본다.
3. list_findings로 기록을 모아 보고, 승인번호가 같은 항목끼리, 같은 직원이
   같은 날 같은 가게에서 쓴 항목끼리 묶어 합계와 함께 글로 적는다.
   작업자는 다른 사람이 맡은 항목을 모르니 여기서 찾아야 한다.
4. 판정이 달라지면 record_findings로 고쳐 기록한다.
끝나면 문제 있는 항목만 짧게 알린다."""

REVIEW = """\
묶음의 기록을 검토해 주세요.
list_findings로 지금 기록을 보고, 필요하면 영수증을 다시 읽으세요.
틀린 판정만 record_findings로 고치고, 맞으면 그대로 두세요."""

Verdict = Literal[
    "정상", "중복 청구", "나눠 결제", "금액 불일치",
    "한도 초과", "출장 밖", "제외 품목",
]


class Finding(BaseModel):
    charge_id: str
    approval_no: str = Field(description="영수증의 승인번호 8자리, 숫자만")
    paid: int = Field(description="영수증에서 실제로 결제한 금액")
    note: str = Field(description=(
        "카드 금액과 같은지, 한도 계산, 제외 품목, 숙박과 택시는 "
        "출장의 지역과 기간, 시각을 차례로 따진 내용"
    ))
    verdict: Verdict  # 까닭을 적은 뒤 판정하도록 맨 뒤에 둠


def expense_tools(
    db: Connection,
    bundle: str,
    only: Sequence[str] | None = None,
    match: bool = False,
) -> list[Tool]:
    """묶음 하나의 도구. only를 주면 그 항목만 보고 기록할 수 있다."""
    charges = {
        row["charge_id"]: dict(row)
        for row in db.execute(
            "SELECT charge_id, employee_id, charged_on, shop, category, "
            "amount, memo FROM charges WHERE bundle_id = ?", [bundle]
        )
        if only is None or row["charge_id"] in only
    }

    def check_ids(ids: Sequence[str]) -> None:
        unknown = [one for one in ids if one not in charges]
        if unknown:
            raise ToolError(f"맡은 항목이 아님: {', '.join(unknown)}")

    @tool(effect="read")
    def list_charges() -> dict:
        """카드 내역과, 이 직원들이 신청한 출장을 본다."""
        staff = {row["employee_id"] for row in charges.values()}
        trips = db.execute(
            "SELECT employee_id, region, start_on, end_on FROM trips "
            "WHERE bundle_id = ?", [bundle]
        )
        return {
            "charges": list(charges.values()),
            "trips": [dict(t) for t in trips if t["employee_id"] in staff],
        }

    @tool(effect="read")
    def read_receipts(charge_ids: list[str]) -> dict:
        """영수증 글을 읽는다. 여러 항목을 한꺼번에 읽을 수 있다."""
        check_ids(charge_ids)
        marks = ", ".join("?" for _ in charge_ids)
        rows = db.execute(
            f"SELECT * FROM receipts WHERE charge_id IN ({marks})",
            charge_ids,
        )
        return {row["charge_id"]: hide_card(row["body"]) for row in rows}

    @tool(effect="write")
    def record_findings(findings: list[Finding]) -> dict:
        """항목별 판정을 기록한다. 이미 적은 항목은 새 판정으로 바꾼다."""
        ids = [finding.charge_id for finding in findings]
        check_ids(ids)
        fixed = confirmed_ids(db, bundle).intersection(ids)
        if fixed:
            raise ToolError(f"이미 확정한 항목: {', '.join(sorted(fixed))}")
        try:
            with db:
                db.executemany(
                    "INSERT OR REPLACE INTO findings "
                    "(charge_id, approval_no, paid, note, verdict) VALUES "
                    "(:charge_id, :approval_no, :paid, :note, :verdict)",
                    [finding.model_dump() for finding in findings],
                )
        except OverflowError:  # 데이터베이스에 담을 수 없는 큰 수
            raise ToolError("paid가 너무 큼. 영수증의 금액을 다시 볼 것")
        done = {row["charge_id"] for row in read_findings(db, bundle)}
        return {
            "recorded": len(findings),
            "not_yet": [one for one in charges if one not in done],
        }

    @tool(effect="read")
    def list_findings() -> dict:
        """지금까지 기록한 판정을 모두 본다."""
        rows = [
            row for row in read_findings(db, bundle)
            if row["charge_id"] in charges
        ]
        if match:  # 견줄 항목은 코드가 찾고 판단은 모델이 한다
            return {"findings": rows, "compare": to_compare(rows)}
        return {"findings": rows}

    return [list_charges, read_receipts, record_findings, list_findings]


def hide_card(text: str) -> str:
    return re.sub(r"\d{4}-\d{4}-\d{4}-(\d{4})", r"****-\1", text)


def read_findings(db: Connection, bundle: str) -> list[dict]:
    rows = db.execute(
        "SELECT charge_id, employee_id, charged_on, shop, amount, "
        "approval_no, paid, note, verdict "
        "FROM findings JOIN charges USING (charge_id) "
        "WHERE bundle_id = ? ORDER BY charge_id", [bundle]
    )
    return [dict(row) for row in rows]


def to_compare(rows: Sequence[dict]) -> list[dict]:
    """승인번호가 같거나, 같은 직원이 같은 날 같은 가게에서 쓴 항목."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups["승인번호가 같음", row["approval_no"]].append(row)
        key = row["employee_id"], row["charged_on"], row["shop"]
        groups["직원, 날짜, 가게가 같음", *key].append(row)
    return [
        {
            "why": key[0],
            "charge_ids": [row["charge_id"] for row in group],
            "paid_total": sum(row["paid"] for row in group),
        }
        for key, group in groups.items() if len(group) > 1
    ]


def confirmed_ids(db: Connection, bundle: str) -> set[str]:
    rows = db.execute(
        "SELECT charge_id FROM findings JOIN charges USING (charge_id) "
        "WHERE bundle_id = ? AND confirmed_by IS NOT NULL", [bundle]
    )
    return {row["charge_id"] for row in rows}


def confirm(db: Connection, bundle: str, by: str) -> int:
    """재무 담당자가 제안된 판정을 확정한다. 에이전트의 도구가 아니다."""
    with db:
        db.execute("BEGIN IMMEDIATE")  # 확인과 확정 사이에 끼어들지 못하게
        blank = db.execute(
            "SELECT count(*) FROM charges LEFT JOIN findings "
            "USING (charge_id) WHERE bundle_id = ? AND verdict IS NULL",
            [bundle],
        ).fetchone()[0]
        if blank:
            raise ToolError(f"판정이 없는 항목 {blank}개. 확정하지 않음")
        done = db.execute(
            "UPDATE findings SET confirmed_by = ? "
            "WHERE confirmed_by IS NULL AND charge_id IN "
            "(SELECT charge_id FROM charges WHERE bundle_id = ?)",
            [by, bundle],
        )
    if done.rowcount == 0:
        raise ToolError("이미 확정한 묶음")
    return done.rowcount


def clear_proposals(db: Connection, bundle: str) -> None:
    """처음부터 다시 대조하도록 제안을 지운다. 확정한 묶음은 안 된다."""
    if confirmed_ids(db, bundle):
        raise ToolError("이미 확정한 묶음")
    with db:
        db.execute(
            "DELETE FROM findings WHERE charge_id IN "
            "(SELECT charge_id FROM charges WHERE bundle_id = ?)", [bundle]
        )


@dataclass(frozen=True)
class Case:
    """대조할 묶음 하나. 모든 구성이 같은 도구를 받는다."""

    db: Connection
    bundle: str
    match: bool = False

    def job(
        self, name: str, system: str, question: str,
        tools: Sequence[Tool] | None = None,
    ) -> Job:
        state = RunState.start(system, f"{self.bundle} {question}")
        return self.next_job(name, state, tools or self.tools())

    def next_job(
        self, name: str, state: RunState, tools: Sequence[Tool]
    ) -> Job:
        dispatch = with_redaction(make_dispatch(tools))
        return Job(name, state, tools, dispatch)

    def tools(self, only: Sequence[str] | None = None) -> list[Tool]:
        return expense_tools(self.db, self.bundle, only, self.match)


async def one_agent(team: Team, case: Case) -> RunState:
    """하나: 에이전트 하나가 한 번 대조한다."""
    return await team.run(case.job("담당", CHECK, "묶음을 대조해 주세요."))


async def one_with_review(team: Team, case: Case) -> RunState:
    """하나+검토: 같은 에이전트가 하던 대화에서 다시 본다."""
    state = await one_agent(team, case)
    return await review_again(team, case, state, case.tools())


async def review_again(
    team: Team, case: Case, state: RunState, tools: Sequence[Tool]
) -> RunState:
    if state.status != "done":
        return state
    text = f"{case.bundle} {REVIEW}"
    state.messages.append(Message(role="user", text=text))
    return await team.run(case.next_job("검토", state, tools))


async def lead_and_workers(team: Team, case: Case) -> RunState:
    """조율+작업자: 조율 담당이 항목을 나눠 맡기고 모아 본다."""

    @tool(effect="write")
    async def assign(
        groups: Annotated[list[list[str]], Field(
            description="작업자마다 맡길 항목 번호 목록"
        )],
    ) -> dict:
        """항목을 작업자들에게 나눠 맡긴다. 작업자들은 동시에 일한다."""
        ask = "묶음에서 맡은 항목을 대조해 주세요."
        done = await team.run_together([
            case.job("작업자", CHECK, ask, case.tools(only=ids))
            for ids in groups
        ])
        return {"reports": [
            state.answer or f"끝내지 못함: {state.status}" for state in done
        ]}

    tools = [*case.tools(), assign]
    ask = "묶음을 대조해 주세요."
    state = await team.run(case.job("조율", LEAD, ask, tools))
    return await review_again(team, case, state, tools)


async def writer_and_reviewer(team: Team, case: Case) -> RunState:
    """작성+검토자: 앞의 대화를 보지 못한 에이전트가 검토한다."""
    state = await one_agent(team, case)
    if state.status != "done":
        return state
    return await team.run(case.job("검토자", CHECK, REVIEW))


Config = Callable[[Team, Case], Awaitable[RunState]]
CONFIGS: dict[str, Config] = {
    "하나": one_agent,
    "하나+검토": one_with_review,
    "조율+작업자": lead_and_workers,
    "작성+검토자": writer_and_reviewer,
}


def reset() -> None:
    """모의 회사를 처음 상태로 되돌린다. 확정한 판정도 지워진다."""
    fresh_db("mulpure.db").close()
    print("처음 상태로 되돌림")


def show(db: Connection, bundle: str) -> None:
    for row in read_findings(db, bundle):
        print(f"{row['charge_id']} {row['verdict']}: {row['note']}")
    names = db.execute(
        "SELECT DISTINCT confirmed_by FROM findings "
        "JOIN charges USING (charge_id) "
        "WHERE bundle_id = ? AND confirmed_by IS NOT NULL", [bundle]
    ).fetchall()
    who = f"{names[0]['confirmed_by']} 확정" if names else "확정 전"
    print(f"{bundle}: {who}")


async def check_bundle(db: Connection, args: argparse.Namespace) -> None:
    """모델에 묶음을 맡긴다. 판정은 제안으로만 남는다."""
    clear_proposals(db, args.bundle)
    path = "recordings/ch09-ask.jsonl"
    team = Team(
        lambda who: ask_llm(path, f"{args.config}/{who}", args.live),
        max_tokens=400_000,
    )
    state = await CONFIGS[args.config](team, Case(db, args.bundle))
    if args.code:
        settle(db, args.bundle)
    print(f"일한 에이전트: {', '.join(team.names)}")
    show(db, args.bundle)
    print(f"\n[{state.status}] {state.answer}\n")
    print(f"모델 호출 {team.model_calls}번, 토큰 {team.tokens:,}개, ", end="")
    print(f"{team.seconds:.0f}초")


async def main() -> None:
    parser = argparse.ArgumentParser()
    commands = ["reset", "start", "show", "confirm"]
    parser.add_argument("command", choices=commands)
    parser.add_argument("bundle", nargs="?", default="P03")
    # 기본값은 새 실험에서 고른 구성(_output/08-confirm.txt)
    parser.add_argument("--config", choices=CONFIGS, default="조율+작업자")
    parser.add_argument(
        "--code", action=argparse.BooleanOptionalAction, default=True,
        help="셈과 비교는 코드가 판정",
    )
    parser.add_argument("--by", help="확정하는 재무 담당자")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.command == "reset" or not Path("mulpure.db").exists():
        reset()
    if args.command == "reset":
        return
    if args.command == "confirm" and not args.by:
        parser.error("confirm에는 --by가 필요함")
    db = connect("mulpure.db")
    if db.execute(
        "SELECT 1 FROM charges WHERE bundle_id = ?", [args.bundle]
    ).fetchone() is None:
        raise SystemExit(f"없는 묶음: {args.bundle}")
    if args.command == "show":
        return show(db, args.bundle)
    try:
        if args.command == "confirm":
            count = confirm(db, args.bundle, args.by)
            return print(f"{args.by} 확정: {count}건")
        await check_bundle(db, args)
    except ToolError as error:
        raise SystemExit(f"하지 않음: {error}")


if __name__ == "__main__":
    asyncio.run(main())
