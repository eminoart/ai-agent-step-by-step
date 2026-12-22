"""재고 도구와 과제의 정답."""

import json
from pathlib import Path

from agentkit.fake import ScriptedLLM
from mulpure.db import fresh_db
from mulpure.tasks.stock import answer_stock, stock_tools

SQL = "SELECT sum(on_hand - reserved) FROM stock WHERE "
# 사람이 정한 뜻을 SQL로 다시 계산
TRUTH = {
    "q01": "sku = 'MP-1003'",
    "q02": "sku = 'MP-1026' AND warehouse = '매장'",
    "q03": "sku = 'MP-1024' AND warehouse = '남부 창고'",
    "q04": "sku IN ('MP-1007', 'MP-1008')",
    "q06": "sku = 'MP-1026' AND warehouse != '매장'",
    "q07": "sku = 'MP-1006'",
    "q09": "sku = 'MP-1014'",
    "q10": "sku IN ('MP-1003', 'MP-1005', 'MP-1006')",
}


def test_expected_answers_match_database():
    lines = Path("evals/stock.jsonl").read_text(encoding="utf-8")
    tasks = {t["id"]: t for t in map(json.loads, lines.splitlines())}
    db = fresh_db()
    for task_id, where in TRUTH.items():
        value = db.execute(SQL + where).fetchone()[0]
        assert tasks[task_id]["expect"] == value, task_id
    packs = db.execute(SQL + "sku = 'MP-1018'").fetchone()[0]
    assert tasks["q05"]["expect"] == packs * 3


async def test_tools_only_read():
    tools = {tool.name: tool for tool in stock_tools(fresh_db())}
    assert {tool.effect for tool in tools.values()} == {"read"}
    found = await tools["find_products"].run({"query": "대나무 도마"})
    assert len(json.loads(found.text)["products"]) == 3
    empty = await tools["find_products"].run({"query": ""})
    assert json.loads(empty.text) == {"products": []}
    wrong = await tools["get_stock"].run({"sku": "MP-9999"})
    assert wrong.is_error


async def test_task_runs_with_fake_model():
    llm = ScriptedLLM([("get_stock", {"sku": "MP-1003"})], "재고: 142")
    state = await answer_stock("큰 도마?", llm, fresh_db())
    _, result = state.finished_calls()[0]
    assert json.loads(result.text)["available_total"] == 142
