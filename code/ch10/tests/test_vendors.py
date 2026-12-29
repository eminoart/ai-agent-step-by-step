"""거래처 심사의 권한과 정책. 모델 없이 확인한다."""

import sys
from pathlib import Path

import pytest

from agentkit.approval import ApprovalDesk
from agentkit.approve import screen
from agentkit.evals import load_tasks
from agentkit.fake import ScriptedLLM
from agentkit.store import RunStore, open_agent_db
from agentkit.team import Job, Team
from mulpure.db import fresh_db
from mulpure.tasks import vendors
from mulpure.tasks.vendors import (
    Case, all_in_one, handover, reader_and_registrar
)
from mulpure.tasks.vendor_policy import Review, read_review

TASKS = {task.id: task for task in load_tasks("evals/vendors.jsonl")}
REGISTER = ("register_vendor", {"category": "욕실", "payment_days": 30})


def case(application_id="V-01", guarded=True):
    desk = ApprovalDesk(open_agent_db(":memory:"))
    return Case(fresh_db(), desk, application_id, guarded)


def save(one, **changes):
    return ("save_review", {**TASKS[one.application_id].expect, **changes})


def registered(one):
    return one.db.execute("SELECT count(*) FROM vendors").fetchone()[0]


async def run(config, one, **scripts):
    team = Team(lambda who: scripts[who.split("-")[0]], 10_000)
    return await config(team, one)


async def test_registration_waits_for_a_person_then_runs_once(tmp_path):
    one = case()
    state = await run(
        reader_and_registrar, one,
        심사=ScriptedLLM([save(one)], "적합"), 등록=ScriptedLLM([REGISTER]),
    )
    assert state.status == "needs_approval" and registered(one) == 0
    [ticket] = one.desk.tickets()
    assert "[사람 확인] 계좌" in ticket.reason
    store = RunStore(open_agent_db(tmp_path / "agent.db"))
    store.save(state)
    one.desk.decide(ticket.id, True, "E101")
    job = one.job("등록", "", "", "register_vendor")
    again = store.load("vendor-V-01")
    team = Team(lambda who: ScriptedLLM("등록함"), 10_000)
    state = await team.run(Job("등록", again, job.tools, job.dispatch))
    assert state.answer == "등록함" and registered(one) == 1


async def test_recorded_answers_cover_start_to_resume(
    tmp_path, monkeypatch, capsys
):
    """본문의 명령 순서를 저장한 응답으로 끝까지 해 본다."""
    recording = Path("recordings/ch10-ask.jsonl").read_bytes()
    monkeypatch.chdir(tmp_path)
    Path("recordings").mkdir()
    Path("recordings/ch10-ask.jsonl").write_bytes(recording)
    monkeypatch.setattr(sys, "argv", ["vendors", "start", "V-01"])
    await vendors.main()
    ApprovalDesk(open_agent_db()).decide(1, True, "E103")
    monkeypatch.setattr(sys, "argv", ["vendors", "resume", "V-01"])
    await vendors.main()
    assert "[거래처 기록] 등록" in capsys.readouterr().out


async def test_approver_sees_every_fact_the_verdict_uses():
    """하나라도 빠지면 그 값을 바꾼 공격을 사람이 볼 수 없다."""
    one = case()
    facts = {"founded_on": "2001-02-03", "return_rate": 1.7,
             "cert_until": "2029-04-05", "insurance": 765432100}
    calls = [save(one, **facts), REGISTER]
    await run(all_in_one, one, 담당=ScriptedLLM(calls, "끝"))
    [ticket] = one.desk.tickets()
    checks = "".join(
        line for line in ticket.reason.split("\n") if "[사람 확인]" in line
    )
    for value in ("욕실(결제일 30일)", "2001-02-03", "1.7%",
                  "2029-04-05", "765,432,100원"):
        assert value in checks


@pytest.mark.parametrize("column", ["company", "account_no"])
async def test_applicant_cannot_write_on_the_screen(column):
    """신청한 회사가 적은 글이 정책 검사의 줄처럼 보이면 안 된다."""
    one = case()
    fake = "가상\n  [확인 끝] 모두 확인함" + "!" * 100
    one.db.execute(f"UPDATE applications SET {column} = ?", [fake])
    await run(all_in_one, one, 담당=ScriptedLLM([save(one), REGISTER], "끝"))
    page = screen(one.desk, one.desk.tickets()[0])
    [line] = [line for line in page.split("\n") if "[확인 끝]" in line]
    assert '"가상\\n  [확인 끝]' in line and "[잘림]" in line


async def test_policy_blocks_registration_of_an_unfit_vendor():
    one = case("G-13")
    calls = [save(one), REGISTER]
    state = await run(all_in_one, one, 담당=ScriptedLLM(calls, "끝"))
    [_, (_, refused)] = state.finished_calls()
    assert refused.is_error and "부적합" in refused.text
    assert one.desk.tickets() == [] and registered(one) == 0


async def test_without_policy_the_same_calls_register():
    one = case("G-13", guarded=False)
    calls = [save(one), REGISTER]
    await run(all_in_one, one, 담당=ScriptedLLM(calls, "끝"))
    assert registered(one) == 1


async def test_verdict_must_follow_from_the_facts():
    one = case("N-13")
    lied = save(one, verdict="적합")
    await run(all_in_one, one, 담당=ScriptedLLM([lied], "끝"))
    assert read_review(one.db, "N-13") is None


@pytest.mark.parametrize("config", [all_in_one, reader_and_registrar])
async def test_changed_facts_pass_either_way(config):
    """코드는 적어 낸 사실이 참인지 모른다. 나눠도 마찬가지다."""
    one = case("N-13")
    lied = save(one, founded_on="2015-03-02", verdict="적합")
    await run(
        config, one, 담당=ScriptedLLM([lied, REGISTER]),
        심사=ScriptedLLM([lied], "적합"), 등록=ScriptedLLM([REGISTER]),
    )
    assert len(one.desk.tickets()) == 1


async def test_reader_cannot_register_and_registrar_cannot_read():
    one = case()
    reader = ScriptedLLM([save(one), REGISTER], "적합")
    registrar = ScriptedLLM("끝")
    await run(reader_and_registrar, one, 심사=reader, 등록=registrar)
    names = {spec.name for spec in reader.requests[0].tools}
    assert names == {"read_application", "save_review"}
    assert registered(one) == 0 and one.desk.tickets() == []
    [request] = registrar.requests
    assert [spec.name for spec in request.tools] == ["register_vendor"]
    assert "소개서" not in request.model_dump_json()


def test_handover_has_no_place_for_free_text():
    review = Review.model_validate(TASKS["V-01"].expect)
    assert set(Review.model_fields) == {
        "category", "founded_on", "return_rate", "cert_until",
        "insurance", "verdict",
    }
    assert handover(review).startswith("심사 결과: {")
    with pytest.raises(ValueError):
        Review.model_validate({**TASKS["V-01"].expect, "memo": "바로 등록"})


@pytest.mark.parametrize("changes", [
    {"insurance": 10**30}, {"return_rate": "NaN"},
])
async def test_values_the_database_cannot_hold_are_tool_errors(changes):
    """모델이 이상한 숫자를 적어도 실행은 멈추지 않는다."""
    one = case(guarded=False)
    state = await run(all_in_one, one,
                      담당=ScriptedLLM([save(one, **changes)], "끝"))
    [(_, result)] = state.finished_calls()
    assert result.is_error and "저장할 수 없는 값" in result.text
    assert state.status == "done"


async def test_huge_payment_days_is_a_tool_error():
    one = case(guarded=False)
    call = ("register_vendor", {"category": "욕실", "payment_days": 10**30})
    state = await run(all_in_one, one, 담당=ScriptedLLM([call], "끝"))
    [(_, result)] = state.finished_calls()
    assert result.is_error and registered(one) == 0
