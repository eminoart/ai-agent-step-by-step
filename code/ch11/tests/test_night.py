"""야간 접수: 스스로 실행하되, 놓치지 않고, 멈출 수 있다."""

import sqlite3
import sys
from pathlib import Path

import pytest

from agentkit import recorder
from agentkit.fake import ScriptedLLM
from agentkit.limits import Cap
from agentkit.llm import NoCredit, Usage
from agentkit.recorder import MissingRecording
from agentkit.store import open_agent_db
from agentkit.tracing import AuditLog
from mulpure.db import fresh_db
from mulpure.tasks import night as task
from mulpure.tasks.night import (
    Night, handle_report, morning_report, new_run, run_night, settle, tonight
)
from mulpure.tasks.night_policy import current_label, same_reports

MODEL = "gemini-3.5-flash-lite"


def label(service="결제", severity="긴급", sure=True):
    return ("label_report", {
        "service": service, "severity": severity, "sure": sure,
    })


PAGE = ("page_oncall", {"message": "확인 필요"})
READ = ("read_report", {})


@pytest.fixture
def night() -> Night:
    audit = AuditLog(sqlite3.connect(":memory:"))
    return Night.open(fresh_db(), open_agent_db(":memory:"), audit, MODEL)


async def handle(night, report_id, *turns):
    state = new_run(night, report_id)
    llm = ScriptedLLM(*turns)
    return await handle_report(night, state, llm), llm


def calls(night) -> list[tuple]:
    return [tuple(row) for row in night.db.execute(
        "SELECT report_id, employee_id, called_by, joined_to FROM calls"
    )]


async def test_urgent_report_wakes_the_right_person(night):
    state, _ = await handle(
        night, "N-08", [READ], [label("출고")], [PAGE], "끝"
    )
    assert state.status == "done" and not settle(night, "N-08")
    assert calls(night) == [("N-08", "E105", "night-agent", None)]


async def test_empty_oncall_table_stops_with_words(night):
    """부를 사람이 없으면 접수를 처리하기 전에 까닭을 적고 멈춘다."""
    night.db.execute("DELETE FROM oncall")
    reports = tonight(night.db)
    stopped = await run_night(night, reports, lambda state: ScriptedLLM())
    assert stopped.startswith("no_oncall: 당직자가 없는 팀: ")
    assert f"남은 접수 {len(reports)}건" in stopped and calls(night) == []


async def test_calm_report_cannot_wake_anyone(night):
    state, _ = await handle(
        night, "N-01", [READ], [label("상품 화면", "낮음")], [PAGE], "끝"
    )
    assert "긴급이 아니라" in state.messages[-2].text
    assert not settle(night, state.meta["report_id"]) and calls(night) == []


async def test_page_needs_a_label_first(night):
    state, _ = await handle(night, "N-02", [READ], [PAGE], "끝")
    assert "분류를 먼저" in state.messages[-2].text


@pytest.mark.parametrize("turns", [
    ([READ], "분류했습니다"),                        # 분류를 저장하지 않음
    ([READ], [label()], "불렀습니다"),               # 부르지 않고 불렀다고 함
    ([READ], [label(severity="보통", sure=False)], "끝"),  # 확신 없음
    ([READ], ""),                                  # 빈 답
])
async def test_code_calls_when_the_model_does_not(night, turns):
    state, _ = await handle(night, "N-02", *turns)
    assert settle(night, state.meta["report_id"])
    assert calls(night) == [("N-02", "E104", "code", None)]
    assert [r["actor"] for r in night.audit.rows()][-1] == "code"


async def test_one_report_wakes_once_and_same_service_is_joined(night):
    again = ("page_oncall", {"message": "다시"})
    state, _ = await handle(
        night, "N-02", [READ], [label()], [PAGE], [again], "끝"
    )
    assert "이미 불렀음" in state.messages[-2].text
    await handle(night, "N-04", [READ], [label()], [PAGE], "끝")
    assert [row[3] for row in calls(night)] == [None, 1]


async def test_phone_number_does_not_reach_model_or_records(night):
    state, llm = await handle(
        night, "N-02", [READ], [label()], [PAGE], "끝"
    )
    seen = " ".join(r.model_dump_json() for r in llm.requests)
    for table in ("spans", "runs"):
        for row in night.agent_db.execute(f"SELECT * FROM {table}"):
            seen += str(tuple(row))
    seen += str([tuple(row) for row in night.audit.rows()])
    assert "0000-1101" not in seen and "전화번호 가림" in seen


async def test_audit_keeps_names_not_words(night):
    bad = ("label_report", {
        "service": "결제", "severity": "000-0000-1101", "sure": True,
    })
    await handle(night, "N-02", [READ], [bad], "끝")
    assert [(r["target"], r["result"]) for r in night.audit.rows()] == [
        ("N-02", "시작"), ("N-02", "거절이나 오류"),
    ]


def test_same_words_are_joined_only_within_half_an_hour():
    def report(number, at, body):
        return {
            "report_id": number, "body": body,
            "received_at": f"2026-12-14T{at}:00",
        }

    assert same_reports([
        report("1", "01:00", "로그인이 안 돼요. 000-0000-1101"),
        report("2", "01:20", "로그인이 안돼요. 000-0000-1102"),
        report("3", "01:40", "로그인이 안 돼요. 000-0000-1103"),
        report("4", "01:41", "로그인이 두 번 돼요."),
    ]) == {"2": "1"}


def script(state) -> ScriptedLLM:
    """어떤 접수든 긴급으로 달고 부른다."""
    turns = [[READ], [label()], [PAGE], "끝"]
    return ScriptedLLM(*turns[state.model_calls:])


async def test_whole_night_and_running_again_does_nothing(night):
    reports = tonight(night.db)
    assert await run_night(night, reports, script) == ""
    before = calls(night)
    assert await run_night(night, reports, script) == ""
    assert calls(night) == before
    assert "N-03 N-02와 같은 글" in morning_report(night, reports)


async def test_total_cap_wakes_a_person_for_the_rest():
    night = Night.open(
        fresh_db(), open_agent_db(":memory:"),
        AuditLog(sqlite3.connect(":memory:")), MODEL,
        per_night=Cap(0.00001, 100),
    )
    reports = tonight(night.db)
    stopped = await run_night(night, reports, script)
    assert stopped.startswith("total_budget") and "8건" in stopped
    row = night.db.execute("SELECT * FROM calls").fetchone()
    assert row["called_by"] == "code" and "8건" in row["message"]
    await run_night(night, reports, script)  # 다시 돌려도 또 깨우지 않음
    assert [r[3] for r in calls(night)] == [None, 1]


async def test_switch_leaves_the_rest_for_later(night):
    reports = tonight(night.db)

    def press(state):
        if state.meta["report_id"] == "N-02" and state.pending:
            night.guard.switch.set(True, "E104", "점검")

    night.show = press
    stopped = await run_night(night, reports, script)
    assert stopped.startswith("stop_switch") and "7건" in stopped
    assert [row[0] for row in calls(night)] == ["N-01"]
    night.show = None
    night.guard.switch.set(False, "E104", "끝")
    assert await run_night(night, reports, script) == ""
    assert "처리하지 못함" not in morning_report(night, reports)


def forgets(state, service="결제") -> ScriptedLLM:
    """긴급으로 달고 부르지 않은 채 끝내는 모델."""
    return ScriptedLLM(*[[label(service)], "분류함"][state.model_calls:])


def one(night, report_id="N-02"):
    return [r for r in tonight(night.db) if r["report_id"] == report_id]


class Killed(BaseException):
    """프로그램이 꺼진 것. except Exception에 잡히지 않는다."""


@pytest.mark.parametrize("name", ["settle", "call_oncall"])
async def test_killed_before_the_call_is_filled_later(
    night, name, monkeypatch
):
    def die(*_):
        raise Killed

    with monkeypatch.context() as patch, pytest.raises(Killed):
        patch.setattr(task, name, die)
        await run_night(night, one(night), forgets)
    assert task.saved_run(night, "N-02").status == "done"
    assert calls(night) == []
    assert "아직 아무도 부르지 않음" in morning_report(night, one(night))
    for _ in range(2):  # 두 번 다시 실행해도 한 번만 부름
        assert await run_night(night, one(night), forgets) == ""
        assert calls(night) == [("N-02", "E104", "code", None)]


async def test_killed_after_the_call_gives_the_same_answer(
    night, monkeypatch
):
    real = task.call_oncall

    def call_and_die(*args):
        real(*args)
        raise Killed

    with monkeypatch.context() as patch, pytest.raises(Killed):
        patch.setattr(task, "call_oncall", call_and_die)
        await run_night(night, one(night), script)
    assert await run_night(night, one(night), script) == ""
    state = task.saved_run(night, "N-02")
    assert state.messages[-2].text == "당직자 E104을(를) 깨움"
    assert calls(night) == [("N-02", "E104", "night-agent", None)]


async def test_switch_also_holds_the_call_left_behind(night, monkeypatch):
    with monkeypatch.context() as patch, pytest.raises(Killed):
        patch.setattr(task, "settle", lambda *_: (_ for _ in ()).throw(
            Killed()
        ))
        await run_night(night, one(night), forgets)
    night.guard.switch.set(True, "E104", "점검")
    stopped = await run_night(night, one(night), forgets)
    assert stopped.startswith("stop_switch") and calls(night) == []
    night.guard.switch.set(False, "E104", "끝")
    assert await run_night(night, one(night), forgets) == ""
    assert len(calls(night)) == 1


async def test_label_fixed_by_a_person_does_not_wake_anyone(night):
    night.db.execute("UPDATE services SET usual_rate = 1")
    calm = [[label(severity="보통")], "끝"]
    await run_night(night, one(night), lambda _: ScriptedLLM(*calm))
    task.relabel(night, "N-02", "긴급", "E104")
    await run_night(night, one(night), script)
    assert calls(night) == []


async def test_alarm_about_the_cap_does_not_stand_for_the_report():
    """상한 알림이 있어도, 이어 한 접수가 긴급이면 맡은 팀을 부른다."""
    db, agent_db = fresh_db(), open_agent_db(":memory:")
    audit = AuditLog(sqlite3.connect(":memory:"))
    low = Night.open(db, agent_db, audit, MODEL, per_night=Cap(0, 100))
    reports = one(low, "N-08")
    stopped = await run_night(low, reports, script)
    assert stopped.startswith("total_budget")
    rows = db.execute("SELECT kind, employee_id FROM calls").fetchall()
    assert [tuple(row) for row in rows] == [("알림", "E104")]
    high = Night.open(db, agent_db, audit, MODEL)
    await run_night(high, reports, lambda state: forgets(state, "출고"))
    rows = db.execute("SELECT kind, employee_id FROM calls").fetchall()
    assert [tuple(row) for row in rows] == [
        ("알림", "E104"), ("신고", "E105"),
    ]


async def test_stopped_after_an_urgent_label_calls_the_team_too():
    night = Night.open(
        fresh_db(), open_agent_db(":memory:"),
        AuditLog(sqlite3.connect(":memory:")), MODEL,
        per_run=Cap(9, 100),
    )

    class Costly(ScriptedLLM):
        async def ask(self, request):
            reply = await super().ask(request)
            used = Usage(input=1 if len(self.requests) == 1 else 9_000_000)
            return reply.model_copy(update={"usage": used})

    reports = one(night, "N-08")
    stopped = await run_night(
        night, reports, lambda _: Costly([label("출고")], [PAGE], "끝")
    )
    assert stopped.startswith("total_budget")
    assert ("N-08", "E105", "code", None) in calls(night)


class Down(ScriptedLLM):
    """몇 번은 답하지 않는 모델."""

    def __init__(self, error, times, *turns):
        super().__init__(*turns)
        self.error, self.times = error, times
        self.tried = 0

    async def ask(self, request):
        self.tried += 1
        if self.times:
            self.times -= 1
            raise self.error
        return await super().ask(request)


async def test_model_that_comes_back_is_asked_again(night, monkeypatch):
    monkeypatch.setattr(task, "PAUSES", (0, 0))
    llm = Down(TimeoutError(), 2, [READ], [label()], [PAGE], "끝")
    assert await run_night(night, one(night), lambda _: llm) == ""
    assert calls(night) == [("N-02", "E104", "night-agent", None)]


@pytest.mark.parametrize("error, tried", [
    (TimeoutError("000-0000-1101"), 3), (NoCredit("402"), 1),
])
async def test_model_that_stays_down_wakes_a_person(
    night, monkeypatch, error, tried
):
    monkeypatch.setattr(task, "PAUSES", (0, 0))
    reports, llm = tonight(night.db), Down(error, 9)
    stopped = await run_night(night, reports, lambda _: llm)
    assert stopped.startswith("model_down") and llm.tried == tried
    assert "남은 접수 8건" in stopped and "1101" not in stopped
    [row] = night.db.execute("SELECT * FROM calls").fetchall()
    assert (row["kind"], row["employee_id"]) == ("알림", "E104")
    assert "처리하지 못한 접수 8건" in row["message"]
    assert "처리하지 못한 접수 8건" in morning_report(night, reports)
    # 돌아오면 하던 접수부터 이어 하고, 같은 때의 알림은 다시 울리지 않음
    await run_night(night, reports, lambda _: Down(error, 9))
    assert [r[3] for r in calls(night)] == [None, 1]
    assert await run_night(night, reports, script) == ""
    assert "처리하지 못함" not in morning_report(night, reports)


def calm_first(night, later: float | None):
    """N-02 때는 멀쩡하고, 8분 뒤 같은 글 N-03 때 오류율이 later가 됨."""
    night.db.execute(
        "DELETE FROM service_events WHERE service = '결제'"
        " AND began_at > '2026-12-14'"
    )
    night.db.execute(
        """INSERT INTO service_events
        (service, began_at, ended_at, error_rate) VALUES
        ('결제', '2026-12-14T01:15:00', '2026-12-14T01:29:00', ?)""",
        [later],
    )
    return [*one(night, "N-02"), *one(night, "N-03")]


@pytest.mark.parametrize("later, again", [
    (1.9, False), (2.0, True), (41, True), (None, True),  # 평소 0.4의 5배
])
async def test_same_words_are_looked_at_again_when_it_gets_worse(
    night, later, again
):
    def by_numbers(state):
        severity = "보통" if state.meta["report_id"] == "N-02" else "긴급"
        page = [[PAGE]] if severity == "긴급" else []
        return ScriptedLLM([label(severity=severity)], *page, "끝")

    reports = calm_first(night, later)
    for _ in range(2):
        assert await run_night(night, reports, by_numbers) == ""
        assert [row[0] for row in calls(night)] == ["N-03"] * again
    text = morning_report(night, reports)
    assert ("N-02와 같은 글" in text) is not again


def cannot_write(night):
    """감사 기록이 막힌 밤."""
    night.audit.db.execute("DROP TABLE audit")


async def test_broken_audit_still_wakes_and_can_go_on(night, capsys):
    reports = [*one(night, "N-07"), *one(night, "N-08")]

    def by_service(state):
        if state.meta["report_id"] == "N-07":
            return ScriptedLLM("끝")
        turns = [[label("출고")], [PAGE], "끝"]
        return ScriptedLLM(*turns[state.model_calls:])

    cannot_write(night)
    assert await run_night(night, one(night, "N-07"), by_service) == ""
    stopped = await run_night(night, reports, by_service)
    assert stopped.startswith("crashed: OperationalError(tracing.py")
    assert "남은 접수 1건" in stopped
    assert current_label(night.db, "N-08") is None  # 못 적으면 바꾸지 않음
    rows = night.db.execute("SELECT kind, employee_id FROM calls")
    assert [tuple(row) for row in rows] == [  # 앞은 분류하지 않은 N-07
        ("신고", "E104"), ("알림", "E104"),
    ]
    assert "감사 기록을 적지 못함" in capsys.readouterr().out
    night.audit = AuditLog(sqlite3.connect(":memory:"))
    assert await run_night(night, reports, by_service) == ""
    assert calls(night)[-1] == ("N-08", "E105", "night-agent", None)


async def test_done_but_not_written_is_not_done_twice(night, capsys):
    """한 뒤의 기록만 실패. 한 일은 남고, '시작'만 적힌 채 밤이 멈춘다."""
    real = night.audit.add

    def fail_after(run_id, actor, action, target, result, approved_by=""):
        if (action, result) == ("page_oncall", "함"):
            raise sqlite3.OperationalError("disk full")
        real(run_id, actor, action, target, result, approved_by)

    def model(state):
        turns = [[label("출고")], [PAGE], "끝"]
        return ScriptedLLM(*turns[state.model_calls:])

    night.audit.add = fail_after
    stopped = await run_night(night, one(night, "N-08"), model)
    assert stopped.startswith("crashed: OperationalError")
    last = night.audit.rows()[-2]  # 마지막 줄은 코드가 부른 알림
    assert (last["action"], last["result"]) == ("page_oncall", "시작")
    night.audit.add = real
    assert await run_night(night, one(night, "N-08"), model) == ""
    rows = night.db.execute("SELECT kind FROM calls WHERE report_id = 'N-08'")
    assert sorted(row["kind"] for row in rows) == ["신고", "알림"]


async def test_program_error_wakes_a_person_without_its_words(
    night, monkeypatch
):
    def broken(*_):
        raise ValueError("000-0000-1101")

    reports = tonight(night.db)
    with monkeypatch.context() as patch:
        patch.setattr(task, "service_facts", broken)
        ask = [("get_service", {"service": "결제"})]
        stopped = await run_night(night, reports, lambda _: ScriptedLLM(ask))
    assert stopped.startswith("crashed: ValueError(test_night.py")
    assert "1101" not in stopped + morning_report(night, reports)
    [row] = night.db.execute("SELECT * FROM calls").fetchall()
    assert row["message"] == "프로그램 오류로 멈춤. 처리하지 못한 접수 8건"
    assert await run_night(night, reports, script) == ""
    assert "처리하지 못함" not in morning_report(night, reports)


async def test_missing_recording_is_not_an_alarm(night):
    def nothing(state):
        raise MissingRecording("없음")

    with pytest.raises(MissingRecording):
        await run_night(night, tonight(night.db), nothing)
    assert calls(night) == []


async def test_command_wakes_a_person_when_audit_is_gone(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    task.reset()
    log = sqlite3.connect("audit.db")
    log.execute("PRAGMA user_version = 1")  # 표를 지운 흔적만 남은 파일
    log.close()

    class Named(ScriptedLLM):
        model, step = MODEL, 0

    monkeypatch.setattr(
        task, "open_llm", lambda *_: Named([label()], [PAGE], "끝")
    )
    monkeypatch.setattr(sys, "argv", ["night", "run"])
    await task.main()
    out = capsys.readouterr().out
    assert "감사 기록을 열지 못함" in out and "crashed: RuntimeError" in out
    assert "프로그램 오류로 멈춤. 처리하지 못한 접수 8건 (E104 깨움)" in out


def same_words(night, count):
    """오류율은 그대로인 개인정보 신고가 1분마다 온다."""
    night.db.execute("DELETE FROM reports WHERE report_id LIKE 'N-%'")
    for number in range(count):
        night.db.execute("INSERT INTO reports VALUES (?, ?, '매장', ?)", [
            f"N-{number:02d}", f"2026-12-14T04:{number:02d}:00",
            "다른 분 주소가 보여요.",
        ])
    return tonight(night.db)


def calm(state) -> ScriptedLLM:
    turns = [[label("상담창", "보통")], "끝"]
    return ScriptedLLM(*turns[state.model_calls:])


@pytest.mark.parametrize("count, woken", [(9, 0), (10, 1), (25, 1)])
async def test_crowd_nobody_was_called_for_wakes_once(night, count, woken):
    reports = same_words(night, count)
    for _ in range(2):  # 다시 실행해도 한 번
        assert await run_night(night, reports, calm) == ""
        assert calls(night) == [("N-00", "E103", "code", None)] * woken
    runs = night.agent_db.execute("SELECT count(*) FROM runs").fetchone()
    assert runs[0] == 1  # 모델에는 첫 신고만 보냄


async def test_crowd_is_counted_on_after_being_killed(night, monkeypatch):
    reports = same_words(night, 12)
    assert await run_night(night, reports[:6], calm) == ""  # 6건까지 하고 꺼짐

    def die(*_):
        raise Killed

    with monkeypatch.context() as patch, pytest.raises(Killed):
        patch.setattr(task, "call_oncall", die)
        await run_night(night, reports, calm)
    assert calls(night) == []
    assert await run_night(night, reports, calm) == ""
    assert calls(night) == [("N-00", "E103", "code", None)]
    row = night.db.execute("SELECT message FROM calls").fetchone()
    assert row[0].startswith("같은 글 10건")


async def test_crowd_a_person_has_seen_is_left_alone(night):
    reports = same_words(night, 12)
    await run_night(night, reports[:2], calm)
    task.relabel(night, "N-00", "낮음", "E103")
    assert await run_night(night, reports, calm) == ""
    assert calls(night) == []


async def test_after_the_switch_code_calls_nobody(night):
    """마지막 답을 기다리는 동안 켜도, 묶음이 커져도 부르지 않는다."""
    def press(state):
        if state.status == "done":
            night.guard.switch.set(True, "E104", "점검")

    night.show = press
    urgent = one(night)
    stopped = await run_night(night, urgent, forgets)
    assert stopped == "stop_switch: E104: 점검. 남은 접수 1건"
    assert calls(night) == []
    assert "N-02 긴급 결제 개발팀, 아직 아무도 부르지 않음" in morning_report(
        night, urgent
    )
    night.guard.switch.set(False, "E104", "끝")
    assert await run_night(night, urgent, forgets) == ""
    assert len(calls(night)) == 1


async def test_switch_also_holds_the_crowd(night):
    reports = same_words(night, 12)
    assert await run_night(night, reports[:9], calm) == ""
    night.guard.switch.set(True, "E104", "점검")
    stopped = await run_night(night, reports, calm)
    assert stopped.startswith("stop_switch") and "3건" in stopped
    assert calls(night) == []
    first = morning_report(night, reports).splitlines()[0]
    assert first.endswith("아직 아무도 부르지 않음")
    night.guard.switch.set(False, "E104", "끝")
    assert await run_night(night, reports, calm) == ""
    assert calls(night) == [("N-00", "E103", "code", None)]


async def test_switch_during_an_outage_alarms_nobody(night, monkeypatch):
    monkeypatch.setattr(task, "PAUSES", (0,))

    class Last(Down):
        async def ask(self, request):
            night.guard.switch.set(True, "E104", "점검")
            return await super().ask(request)

    stopped = await run_night(
        night, one(night), lambda _: Last(TimeoutError(), 9)
    )
    assert stopped.startswith("stop_switch") and calls(night) == []


async def test_joined_report_reaches_the_person_quietly(night):
    reports = [*one(night, "N-02"), *one(night, "N-04")]
    for _ in range(2):  # 다시 실행해도 메시지는 하나
        await run_night(night, reports, script)
        [row] = night.db.execute("SELECT * FROM quiet_messages").fetchall()
    assert row["employee_id"] == "E104" and row["call_id"] == 2
    assert row["body"] == "N-04 결제: 확인 필요"


@pytest.mark.skipif(
    not Path(task.RECORDING).exists(), reason="11장의 저장 응답이 없음"
)
async def test_live_run_does_not_change_recordings(
    monkeypatch, tmp_path, capsys
):
    def fake(*_):
        llm = ScriptedLLM([READ], [label()], [PAGE], "끝")
        llm.model = MODEL
        return llm

    before = Path(task.RECORDING).read_bytes()
    monkeypatch.setattr(
        task, "RECORDING", str(Path(task.RECORDING).resolve())
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(recorder, "GeminiLLM", fake)
    monkeypatch.delenv("AGENT_MODEL", raising=False)
    monkeypatch.setattr(sys, "argv", ["night", "run", "--live"])
    await task.main()
    assert "모두 처리함" in capsys.readouterr().out
    assert Path(task.RECORDING).read_bytes() == before
    monkeypatch.setattr(
        sys, "argv", ["night", "relabel", "N-01", "낮음", "--by", "E104"]
    )
    await task.main()
    assert "N-01 낮음" in capsys.readouterr().out
