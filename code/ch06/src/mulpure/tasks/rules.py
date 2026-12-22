"""2장: 휴가·복지 규정을 찾아 답하기."""

import argparse
import asyncio
import re
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated

from pydantic import Field

import mulpure
from agentkit.llm import LLM
from agentkit.loop import Watch, run_agent
from agentkit.recorder import ask_llm
from agentkit.state import RunState
from agentkit.tools import Tool, ToolError, tool
from mulpure.db import fresh_db
from mulpure.tasks.stock import show_step

RULES = Path(mulpure.__file__).parent / "data" / "rules"

SHORT = f"""\
너는 물푸레살림 인사팀을 도와 직원의 휴가·복지 문의에 답한다.
오늘은 {mulpure.TODAY}이다. 회사 규정에 있는 내용으로만 답한다.
규정에 적혀 있지 않은 경우는 된다거나 안 된다고 하지 않고 담당자에게 넘긴다.
짧게 답하고, 마지막 줄에 '결론: '과 아래 가운데 하나를 적는다.
- 숫자와 단위(예: 3일, 200000원). 받는 것이 없으면 0
- 날짜(예: 2026-01-31)
- 가능, 불가, 필요, 불필요, 대상, 대상 아님
- 담당자 확인"""

STEPS = SHORT + """

답하기 전에 이 순서를 지킨다.
1. get_employee로 고용 형태, 입사일, 근무지를 확인한다.
2. search_rules로 관련 규정을 찾고, read_rule로 원문을 끝까지 읽는다.
3. 원문이 다른 규정을 가리키면 그 규정도 읽는다.
4. 나중에 시행된 개정 안내가 그 내용을 바꾸는지 확인한다.
5. 직원의 조건에 맞는 문장을 골라 계산하고 답한다."""


def rule_texts() -> dict[str, str]:
    return {
        path.stem: path.read_text(encoding="utf-8")
        for path in sorted(RULES.glob("*.md"))
    }


def rule_tools(db: Connection) -> list[Tool]:
    texts = rule_texts()

    @tool(effect="read")
    def search_rules(
        query: Annotated[str, Field(description="찾을 낱말들")],
    ) -> dict:
        """규정을 찾는다. 낱말이 든 문장을 규정마다 하나씩 보여 준다."""
        words = query.split()
        found = []
        for rule_id, text in texts.items():
            lines = text.splitlines()
            best = max(lines, key=lambda s: sum(w in s for w in words))
            hits = sum(word in text for word in words)
            if hits:
                title = lines[0].removeprefix("# ")
                found.append((hits, {"title": title, "line": best}))
        found.sort(key=lambda item: -item[0])
        return {"rules": [row for _, row in found[:5]]}

    @tool(effect="read")
    def read_rule(
        rule_id: Annotated[str, Field(description="규정 번호. 예: HR-01")],
    ) -> str:
        """규정 하나의 원문을 모두 읽는다."""
        if rule_id not in texts:
            raise ToolError(f"없는 규정: {rule_id}. search_rules로 찾기")
        return texts[rule_id]

    @tool(effect="read")
    def get_employee(
        employee_id: Annotated[str, Field(description="사번. 예: E101")],
    ) -> dict:
        """직원의 입사일, 고용 형태, 소속, 근무지, 태어난 해를 본다."""
        row = db.execute(
            "SELECT * FROM employees WHERE employee_id = ?", [employee_id]
        ).fetchone()
        if row is None:
            raise ToolError(f"없는 사번: {employee_id}")
        return dict(row)

    return [search_rules, read_rule, get_employee]


async def answer_rules(
    employee_id: str,
    question: str,
    llm: LLM,
    db: Connection,
    system: str = STEPS,
    watch: Watch | None = None,
) -> RunState:
    text = f"[사번 {employee_id}] {question}"
    state = RunState.start(system, text, employee_id=employee_id)
    return await run_agent(state, llm, rule_tools(db), watch=watch)


def read_conclusion(text: str) -> float | str:
    """'결론:' 줄을 비교하기 쉬운 값으로 바꾼다."""
    lines = re.findall(r"결론\W*:\W*(.+)", text)
    if not lines:
        return "형식 없음"
    value = lines[-1].strip(" .*").replace(",", "")
    if re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    number = re.match(r"([\d.]+)\s*(만)?", value)
    if number:
        return float(number[1]) * (10_000 if number[2] else 1)
    # 첫 채점에서 맞는 답을 틀렸다고 한 표현
    return "불가" if value == "대상 아님" else value


def opened_rules(state: RunState) -> set[str]:
    """실제로 원문을 연 규정 번호."""
    return {
        call.args["rule_id"]
        for call, result in state.finished_calls()
        if call.name == "read_rule" and not result.is_error
    }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("employee_id")
    parser.add_argument("question")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    llm = ask_llm("recordings/ch02-ask.jsonl", args.question, args.live)
    state = await answer_rules(
        args.employee_id, args.question, llm, fresh_db(), watch=show_step
    )
    print("\n연 규정:", ", ".join(sorted(opened_rules(state))) or "없음")


if __name__ == "__main__":
    asyncio.run(main())
