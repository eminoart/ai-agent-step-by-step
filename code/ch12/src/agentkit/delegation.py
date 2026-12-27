"""위임 기준표: 사람이 읽는 표를 코드가 읽어 실행 여부를 정한다.

  uv run python -m agentkit.delegation [파일]
"""

import argparse
import json
import sqlite3
import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from agentkit.approval import ApprovalDesk
from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.policy import Approval, Decision, Policy, with_policy
from agentkit.state import RunState
from agentkit.tools import Tool, ToolResult, failed

Level = Literal["조회", "초안", "승인", "자동"]
SCOPES: dict[str, Level] = {  # 사람이 읽는 말과 코드가 읽는 말
    "조회": "조회", "초안": "초안",
    "승인받고 실행": "승인", "스스로 실행": "자동",
}
ORDER = list(SCOPES.values())  # 뒤로 갈수록 권한이 크다


class Auto(BaseModel):
    """스스로 실행을 어디까지 켰는가. 켜지 않은 곳은 승인으로 간다."""

    model_config = ConfigDict(extra="forbid")
    stage: Literal["그림자", "일부", "전체"]
    only: list[str] = []  # '일부'일 때 스스로 실행할 곳


class Job(BaseModel):
    """기준표 한 줄. 모르는 칸이 있으면 읽지 않는다."""

    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    scope: str
    if_wrong: str
    undo: str
    sent_out: str
    guards: list[str]
    evidence: str
    tools: dict[str, Level]
    limits: dict[str, int] = {}  # 업무의 규칙이 읽는 조건
    auto: Auto | None = None

    def problems(self) -> list[str]:
        """빈칸과 앞뒤가 맞지 않는 곳."""
        found = [
            f"{key} 칸이 비어 있음" for key, value in self
            if key not in ("auto", "limits") and not value
        ]
        most = max(self.tools.values(), key=ORDER.index, default="조회")
        words = [word for word in SCOPES if self.scope.startswith(word)]
        if not words:
            found.append(f"scope는 {', '.join(SCOPES)} 가운데 하나로 시작")
        elif ORDER.index(most) > ORDER.index(SCOPES[words[0]]):
            found.append(f"scope는 {words[0]}인데 도구에 {most}이(가) 있음")
        if most == "자동" and not (self.auto and self.limits):
            found.append("자동이면 [job.limits]와 [job.auto]도 적어야 함")
        if self.auto and self.auto.stage == "일부" and not self.auto.only:
            found.append("일부에만 켜려면 only에 켤 곳을 적어야 함")
        return found

    def decide(self, tool: str, rule: Decision, part: str) -> Decision:
        """표와 정책 가운데 더 엄한 쪽을 따른다."""
        if tool not in self.tools:
            return Decision("deny", f"{tool}은(는) 위임 기준표에 없음")
        if rule.kind != "allow" or self.tools[tool] == "초안":
            return rule
        if self.tools[tool] == "자동" and self.auto:
            if self.auto.stage == "전체" or (
                self.auto.stage == "일부" and part in self.auto.only
            ):
                return rule
            why = f"스스로 실행을 아직 켜지 않은 곳({part or '전체'})"
            return Decision("ask", f"{rule.reason}\n  {why}")
        return Decision("ask", rule.reason)


def load_jobs(path: str | Path = "delegation.toml") -> dict[str, Job]:
    """표를 읽는다. 한 줄이라도 이상하면 아무것도 맡기지 않는다."""
    text = Path(path).read_text(encoding="utf-8")
    jobs = [Job(**row) for row in tomllib.loads(text).get("job", [])]
    wrong = [
        f"{job.id or '이름 없음'}: {why}"
        for job in jobs for why in job.problems()
    ]
    names = [job.id for job in jobs]
    wrong += [
        f"{name}: 두 번 적음" for name in set(names) if names.count(name) > 1
    ]
    if wrong:
        raise ValueError(f"{path}\n  " + "\n  ".join(wrong))
    return dict(zip(names, jobs))


def with_table(
    inner: Dispatch, tools: Sequence[Tool], job: Job
) -> Dispatch:
    """맨 바깥 문. 표에 적지 않은 도구는 안쪽으로 보내지 않는다."""
    for tool in tools:  # 도구를 만든 사람과 표를 적은 사람의 말이 다름
        reads = job.tools.get(tool.name, "조회") == "조회"
        if tool.name in job.tools and reads != (tool.effect == "read"):
            level = job.tools[tool.name]
            raise ValueError(f"{tool.name}: {tool.effect}인데 표는 {level}")

    names = [tool.name for tool in tools]

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        if call.name not in names:  # 모델이 지어낸 이름. 1장과 같은 답
            return failed(
                f"없는 도구: {call.name}. 있는 도구: {', '.join(names)}"
            )
        if call.name not in job.tools:
            return failed(f"{call.name}은(는) 위임 기준표에 없어 거절함")
        return await inner(call, state)

    return dispatch


# 요청이 어느 곳의 일인지. 일부에만 켤 때 only와 견준다
Part = Callable[[ToolCall, RunState], str]


def with_delegation(
    inner: Dispatch,
    tools: Sequence[Tool],
    job: Job,
    policy: Policy,
    approval: Approval,
    part: Part,
    shadow: "ShadowLog",
) -> Dispatch:
    """표에 있는지 보고, 정책과 견줘 실행·승인·거절을 가른다."""

    def rule_for(name: str):
        def rule(call: ToolCall, state: RunState) -> Decision:
            found = policy.check(call, state)
            return job.decide(name, found, part(call, state))

        return rule

    writes = [tool.name for tool in tools if tool.effect == "write"]
    rules = {name: rule_for(name) for name in writes}
    checked = with_policy(
        inner, tools, Policy(policy.version, rules), approval
    )

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        shadowing = job.auto and job.auto.stage == "그림자"
        if shadowing and job.tools[call.name] == "자동":
            return shadow.pretend(call, state, policy.check(call, state))
        return await checked(call, state)

    return with_table(dispatch, tools, job)


def unless_denied(desk: ApprovalDesk, inner: Dispatch) -> Dispatch:
    """스스로 실행하기 전에 본다. 사람의 거절은 표를 바꿔도 남는다."""

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        answered = [
            ticket for ticket in desk.tickets(
                "run_id = ? AND tool = ? AND decided_by != ''",
                state.meta["run_id"], call.name,
            ) if ticket.args in (call.args, {})  # {}는 보관 기간이 지나 지움
        ]
        if answered and answered[-1].status == "denied":
            why = answered[-1].note or "까닭 기록 없음"
            return failed(
                f"담당자가 거절함: {why}. 같은 요청은 다시 하지 말 것"
            )
        return await inner(call, state)

    return dispatch


SHADOW = """
CREATE TABLE IF NOT EXISTS shadow (
    id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    args TEXT NOT NULL,
    would TEXT NOT NULL,
    reason TEXT NOT NULL
)"""


class ShadowLog:
    """그림자 실행: 바꾸지 않고, 켰다면 무엇을 했을지만 적는다."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db
        db.row_factory = sqlite3.Row
        db.execute(SHADOW)

    def pretend(
        self, call: ToolCall, state: RunState, decision: Decision
    ) -> ToolResult:
        if decision.kind == "deny":  # 켰을 때와 같은 거절
            return failed(
                f"정책에 맞지 않아 실행하지 않음: {decision.reason}"
            )
        would = "스스로 실행" if decision.kind == "allow" else "승인 요청"
        args = json.dumps(call.args, ensure_ascii=False)
        with self.db:
            self.db.execute(
                """INSERT INTO shadow (run_id, tool, args, would, reason)
                VALUES (?, ?, ?, ?, ?)""",
                [
                    state.meta["run_id"], call.name, args, would,
                    decision.reason,
                ],
            )
        return ToolResult(text="요청을 적어 둠. 담당자가 이어서 처리함")

    def rows(self) -> list[dict[str, Any]]:
        return [
            {**row, "args": json.loads(row["args"])}
            for row in self.db.execute("SELECT * FROM shadow ORDER BY id")
        ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", default="delegation.toml")
    args = parser.parse_args()
    try:
        jobs = load_jobs(args.path)
    except ValueError as error:
        raise SystemExit(f"고칠 곳이 있음\n{error}")
    for job in jobs.values():
        print(f"{job.id}: {job.scope}")
        for tool, level in job.tools.items():
            print(f"  {level}  {tool}")
        if job.auto:
            only = f"({', '.join(job.auto.only)})" if job.auto.only else ""
            print(f"  스스로 실행: {job.auto.stage}{only}, 조건 {job.limits}")


if __name__ == "__main__":
    main()
