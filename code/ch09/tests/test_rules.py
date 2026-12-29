"""규정 도구와 채점."""

import json

import pytest

from agentkit.fake import ScriptedLLM
from mulpure.db import fresh_db
from mulpure.tasks.rules import (
    answer_rules, opened_rules, read_conclusion, rule_texts, rule_tools
)


@pytest.mark.parametrize("text, value", [
    ("설명\n결론: 7.5일", 7.5),
    ("**결론: 25만 원**", 250_000),
    ("결론: 300,000원", 300_000),
    ("결론: 2027-06-30까지", "2027-06-30"),
    ("결론: 담당자 확인.", "담당자 확인"),
    ("결론: 대상 아님", "불가"),
    ("3일입니다", "형식 없음"),
])
def test_conclusion_ignores_wording(text, value):
    assert read_conclusion(text) == value


def test_needed_rules_exist():
    lines = open("evals/rules.jsonl", encoding="utf-8")
    needs = {rule for line in lines for rule in json.loads(line)["needs"]}
    assert needs <= set(rule_texts())


async def test_tools():
    tools = {tool.name: tool for tool in rule_tools(fresh_db())}
    assert {tool.effect for tool in tools.values()} == {"read"}
    found = await tools["search_rules"].run({"query": "조부모 사망"})
    titles = [r["title"][:5] for r in json.loads(found.text)["rules"]]
    assert {"HR-04", "HR-13"} <= set(titles)
    assert (await tools["read_rule"].run({"rule_id": "HR-99"})).is_error
    assert (await tools["get_employee"].run({"employee_id": "?"})).is_error


async def test_right_answer_without_opening_rule_is_visible():
    llm = ScriptedLLM(
        [("search_rules", {"query": "조부모"})], "결론: 4일"
    )
    state = await answer_rules("E103", "며칠?", llm, fresh_db())
    assert read_conclusion(state.answer) == 4
    assert opened_rules(state) == set()
