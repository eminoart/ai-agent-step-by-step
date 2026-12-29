"""경비 도구와 네 구성. 모델 없이 확인한다."""

import json
from sqlite3 import IntegrityError

import pytest

from agentkit.fake import ScriptedLLM
from agentkit.team import Team
from agentkit.tools import ToolError
from mulpure.db import fresh_db
from mulpure.expense_rules import settle
from mulpure.tasks import expenses
from mulpure.tasks.expenses import (
    Case, clear_proposals, confirm, confirmed_ids, expense_tools, hide_card,
    lead_and_workers, one_with_review, read_findings, to_compare,
    writer_and_reviewer,
)

BUNDLE = "P03"


def finding(number, verdict="정상", approval="11112222", paid=9000):
    return {
        "charge_id": f"{BUNDLE}-{number:02d}", "approval_no": approval,
        "paid": paid, "note": "확인", "verdict": verdict,
    }


def by_name(tools):
    return {tool.name: tool for tool in tools}


def record(*numbers, **values):
    rows = [finding(number, **values) for number in numbers]
    return [("record_findings", {"findings": rows})]


async def test_worker_cannot_see_or_write_other_items():
    db = fresh_db()
    tools = by_name(expense_tools(db, BUNDLE, only=[f"{BUNDLE}-01"]))
    listed = json.loads((await tools["list_charges"].run({})).text)
    assert [c["charge_id"] for c in listed["charges"]] == [f"{BUNDLE}-01"]
    read = await tools["read_receipts"].run(
        {"charge_ids": [f"{BUNDLE}-02"]})
    write = await tools["record_findings"].run({"findings": [finding(2)]})
    assert read.is_error and write.is_error
    assert read_findings(db, BUNDLE) == []


async def test_recording_again_replaces_the_verdict():
    db = fresh_db()
    tools = by_name(expense_tools(db, BUNDLE))
    await tools["record_findings"].run({"findings": [finding(1)]})
    result = await tools["record_findings"].run(
        {"findings": [finding(1, "중복 청구")]})
    assert len(json.loads(result.text)["not_yet"]) == 5
    [row] = read_findings(db, BUNDLE)
    assert row["verdict"] == "중복 청구"


async def test_a_number_too_big_to_store_is_an_error_not_a_crash():
    db = fresh_db()
    tools = by_name(expense_tools(db, BUNDLE))
    result = await tools["record_findings"].run(
        {"findings": [finding(1), finding(2, paid=10**30)]})
    assert result.is_error and "너무 큼" in result.text
    assert read_findings(db, BUNDLE) == []  # 하나도 저장하지 않음


async def test_card_numbers_do_not_leave():
    tools = by_name(expense_tools(fresh_db(), BUNDLE))
    result = await tools["read_receipts"].run(
        {"charge_ids": [f"{BUNDLE}-01"]})
    assert "9999-0000" not in result.text and "****-" in result.text
    assert hide_card("9999-0000-1234-5678") == "****-5678"


def test_code_finds_what_to_compare():
    row = {"employee_id": "E101", "charged_on": "2026-11-02",
           "shop": "솔잎식당", "paid": 9000}
    rows = [
        {**row, "charge_id": "a", "approval_no": "1"},
        {**row, "charge_id": "b", "approval_no": "2"},
        {**row, "charge_id": "c", "approval_no": "2",
         "employee_id": "E102"},
    ]
    groups = to_compare(rows)
    assert [g["charge_ids"] for g in groups] == [["a", "b"], ["b", "c"]]
    assert groups[0]["paid_total"] == 18000


async def run(config, scripts):
    db = fresh_db()
    team = Team(lambda who: scripts[who], 10_000)
    state = await config(team, Case(db, BUNDLE))
    return db, team, state


async def test_review_continues_the_same_conversation():
    scripts = {"담당-1": ScriptedLLM(record(1), "끝"),
               "검토-2": ScriptedLLM(record(1, verdict="한도 초과"), "고침")}
    db, _, state = await run(one_with_review, scripts)
    assert len(scripts["검토-2"].requests[0].messages) == 5
    assert read_findings(db, BUNDLE)[0]["verdict"] == "한도 초과"
    assert state.answer == "고침"


async def test_separate_reviewer_starts_clean():
    scripts = {"담당-1": ScriptedLLM(record(1), "끝"),
               "검토자-2": ScriptedLLM("그대로 둠")}
    await run(writer_and_reviewer, scripts)
    assert len(scripts["검토자-2"].requests[0].messages) == 1


async def test_lead_gives_each_worker_its_part():
    groups = [[f"{BUNDLE}-0{n}" for n in part] for part in ("123", "456")]
    scripts = {
        "조율-1": ScriptedLLM([("assign", {"groups": groups})], "모음"),
        "작업자-2": ScriptedLLM(record(1, 2, 3), "앞쪽 끝"),
        "작업자-3": ScriptedLLM(record(4, 5, 6), "뒤쪽 끝"),
        "검토-4": ScriptedLLM("그대로 둠"),
    }
    db, team, _ = await run(lead_and_workers, scripts)
    assert len(read_findings(db, BUNDLE)) == 6
    report = scripts["조율-1"].requests[1].messages[-1].text
    assert "앞쪽 끝" in report and "뒤쪽 끝" in report
    names = {spec.name for spec in scripts["작업자-2"].requests[0].tools}
    assert "assign" not in names


async def filled(db, *numbers):
    tools = by_name(expense_tools(db, BUNDLE))
    rows = [finding(number, approval=f"{number:08d}") for number in numbers]
    await tools["record_findings"].run({"findings": rows})
    return tools


async def test_only_the_person_confirms():
    db = fresh_db()
    tools = await filled(db, 1, 2, 3, 4, 5, 6)
    assert set(tools) == {"list_charges", "read_receipts",
                          "record_findings", "list_findings"}
    assert confirm(db, BUNDLE, "재무 담당") == 6


async def test_half_recorded_bundle_is_not_confirmed():
    db = fresh_db()
    await filled(db, 1, 2, 3, 4)
    with pytest.raises(ToolError, match="판정이 없는 항목 2개"):
        confirm(db, BUNDLE, "재무 담당")
    assert confirmed_ids(db, BUNDLE) == set()


async def test_confirmed_verdicts_cannot_be_recorded_again():
    db = fresh_db()
    tools = await filled(db, 1, 2, 3, 4, 5, 6)
    confirm(db, BUNDLE, "재무 담당")
    before = everything(db)
    result = await tools["record_findings"].run(
        {"findings": [finding(1, "중복 청구")]})
    assert result.is_error and "이미 확정한 항목" in result.text
    with pytest.raises(ToolError, match="이미 확정한 묶음"):
        clear_proposals(db, BUNDLE)
    assert everything(db) == before


async def test_code_leaves_confirmed_verdicts_alone():
    db = fresh_db()
    await filled(db, 1, 2, 3, 4, 5, 6)  # 금액이 틀려 코드가 바꾸려 할 값
    confirm(db, BUNDLE, "재무 담당")
    before = everything(db)
    settle(db, BUNDLE)
    assert everything(db) == before


async def test_second_person_cannot_replace_the_first():
    db = fresh_db()
    await filled(db, 1, 2, 3, 4, 5, 6)
    confirm(db, BUNDLE, "재무 담당")
    before = everything(db)
    with pytest.raises(ToolError, match="이미 확정한 묶음"):
        confirm(db, BUNDLE, "다른 사람")
    assert everything(db) == before


@pytest.mark.parametrize("query", [
    "UPDATE findings SET verdict = '한도 초과'",
    "UPDATE findings SET confirmed_by = NULL",
    "DELETE FROM findings",
    "INSERT OR REPLACE INTO findings SELECT charge_id, '1', 1, '', "
    "'정상', NULL FROM charges WHERE bundle_id = 'P03'",
])
async def test_database_keeps_confirmed_rows(query):
    """검사를 빠뜨린 코드가 있어도 데이터베이스가 막는다."""
    db = fresh_db()
    await filled(db, 1, 2, 3, 4, 5, 6)
    confirm(db, BUNDLE, "재무 담당")
    before = everything(db)
    with pytest.raises(IntegrityError, match="이미 확정한 항목"):
        db.execute(query)
    assert everything(db) == before


def everything(db):
    return [tuple(row) for row in db.execute("SELECT * FROM findings")]


async def test_commands_keep_what_was_confirmed(
    monkeypatch, tmp_path, capsys
):
    """확정은 따로 치는 명령이고, 다음 실행이 앞의 확정을 지우지 않는다."""
    monkeypatch.chdir(tmp_path)

    def hired(path, name, live):
        assert name == "하나/담당-1"
        llm = ScriptedLLM(record(1, 2, 3, 4, 5, 6), "끝")
        llm.model = "gemini-3.5-flash-lite"
        return llm

    monkeypatch.setattr(expenses, "ask_llm", hired)

    async def call(*args):
        monkeypatch.setattr("sys.argv", ["expenses", *args])
        await expenses.main()
        return capsys.readouterr().out

    assert "P03: 확정 전" in await call("start", "P03", "--config", "하나")
    assert "정재무 확정: 6건" in await call("confirm", "P03", "--by", "정재무")
    assert "P03: 정재무 확정" in await call("show", "P03")
    with pytest.raises(SystemExit, match="이미 확정한 묶음"):
        await call("start", "P03", "--config", "하나")
    with pytest.raises(SystemExit):  # 누가 확정하는지 적어야 함
        await call("confirm", "P03")
    await call("reset")
    assert "P03: 확정 전" in await call("show", "P03")
