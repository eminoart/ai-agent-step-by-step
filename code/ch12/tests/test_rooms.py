"""회의실: 스스로 옮길 때, 승인받을 때, 되돌릴 때. 모델 없이 확인한다."""

import asyncio
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import mulpure
from agentkit.approval import ApprovalDesk
from agentkit.delegation import Auto, ShadowLog, load_jobs
from agentkit.fake import ScriptedLLM
from agentkit.limits import Cap
from agentkit.llm import ToolCall, Usage
from agentkit.store import open_agent_db
from agentkit.tools import ToolError
from agentkit.tracing import AuditLog, show_run, tidy
from mulpure.db import connect, fresh_db
from mulpure.tasks import rooms
from mulpure.tasks.room_policy import (
    Move, read_meeting, room_policy, taken_by, why_ask, why_not
)
from mulpure.tasks.rooms import (
    Office, move_now, new_request, tidy_rooms, undo, undo_by_person
)

JOB = load_jobs()["rooms"]
INSIDE = Move(meeting_id="MT-089", room_id="RM-401")   # RQ-10, 3층
GUESTS = Move(meeting_id="MT-077", room_id="RM-202")   # RQ-09, 3층
LATER = mulpure.NOW + timedelta(minutes=60)


def office_for(job=JOB, **caps):
    """새 회사와 빈 기록. 기록은 모두 메모리에 둔다."""
    audit = AuditLog(sqlite3.connect(":memory:"))
    agent_db = open_agent_db(":memory:")
    return Office.open(fresh_db(), agent_db, audit, job, **caps)


async def run(name, move, stage="일부", *more):
    job = JOB.model_copy(update={"auto": Auto(stage=stage, only=["3층"])})
    llm = ScriptedLLM([("move_meeting", move.model_dump())], *more, "끝")
    office = office_for(job)
    state = await tidy_rooms(office, new_request(name), llm)
    return office, state, llm


def tickets(office):
    return ApprovalDesk(office.agent_db).tickets()


def done_by(office):
    return [(row["result"], row["approved_by"]) for row in office.audit.rows()]


def room_of(db, move):
    return read_meeting(db, move.meeting_id)["room_id"]


async def test_inside_meeting_moves_without_a_person():
    office, state, _ = await run("RQ-10", INSIDE)
    assert state.status == "done" and tickets(office) == []
    assert room_of(office.db, INSIDE) == "RM-401"
    assert done_by(office) == [("시작", ""), ("함", "위임 기준표")]
    [row, _] = office.audit.rows()
    assert row["target"] == "RQ-10 MT-089 -> RM-401"


async def test_meeting_with_guests_waits_then_moves_once():
    office, state, _ = await run("RQ-09", GUESTS)
    assert state.status == "needs_approval"
    assert room_of(office.db, GUESTS) == "RM-301"
    [ticket] = tickets(office)
    assert "외부 참석자 2명" in ticket.reason
    assert ApprovalDesk(office.agent_db).decide(ticket.id, True, "E107")
    llm = ScriptedLLM("옮김")
    state = await tidy_rooms(office, state, llm)
    assert state.answer == "옮김"
    assert room_of(office.db, GUESTS) == "RM-202"
    assert done_by(office) == [
        ("시작", ""), ("멈춤(needs_approval)", ""), ("시작", ""), ("함", "E107"),
    ]


async def test_shadow_run_moves_nothing():
    office, state, _ = await run("RQ-10", INSIDE, "그림자")
    db = office.db
    assert state.status == "done" and room_of(db, INSIDE) == "RM-301"
    rows = ShadowLog(office.agent_db).rows()
    assert [row["would"] for row in rows] == ["스스로 실행"]
    assert office.audit.rows() == []  # 한 일이 없으니 '함'도 없음
    assert db.execute("SELECT count(*) FROM room_notices").fetchone()[0] == 0


async def test_level_can_be_turned_back_to_approval():
    """표에서 자동을 승인으로 바꾸면 곧바로 사람에게 간다."""
    job = JOB.model_copy(update={
        "tools": {**JOB.tools, "move_meeting": "승인"}, "auto": None,
    })
    llm = ScriptedLLM([("move_meeting", INSIDE.model_dump())])
    state = await tidy_rooms(office_for(job), new_request("RQ-10"), llm)
    assert state.status == "needs_approval"


async def test_switch_and_budgets_stop_the_job():
    script = [("move_meeting", INSIDE.model_dump())], "끝"
    office, llm = office_for(), ScriptedLLM(*script)
    office.guard.switch.set(True, "E107", "점검")
    state = await tidy_rooms(office, new_request("RQ-10"), llm)
    assert state.status == "stop_switch" and llm.requests == []
    office.guard.switch.set(False, "E107", "점검 끝")
    state = await tidy_rooms(office, state, llm)
    assert state.status == "done"
    assert room_of(office.db, INSIDE) == "RM-401"
    stops = {"per_run": "run_budget", "per_day": "total_budget"}
    for cap, status in stops.items():
        office = office_for(**{cap: Cap(dollars=0.000001, seconds=60)})
        used = CostlyLLM(*script)
        state = await tidy_rooms(office, new_request("RQ-10"), used)
        assert state.status == status
        assert room_of(office.db, INSIDE) == "RM-301"  # 옮기기 전에 멈춤


class CostlyLLM(ScriptedLLM):
    async def ask(self, request):
        reply = await super().ask(request)
        return reply.model_copy(update={"usage": Usage(input=900, output=50)})


async def test_trace_shows_model_calls_and_tools():
    office, *_ = await run("RQ-10", INSIDE)
    text = show_run(office.agent_db, "rooms-RQ-10")
    assert "invoke_agent room-agent" in text and "chat gemini" in text
    assert "execute_tool move_meeting" in text


def test_undo_is_audited_even_when_refused():
    office = office_for()
    move_now(office.db, "RQ-10", INSIDE)
    late = LATER + timedelta(minutes=1)
    for by, now in (("E999", LATER), ("E107", late)):
        with pytest.raises(ToolError):
            undo_by_person(office, 1, by, now)
    undo_by_person(office, 1, "E107", LATER)
    results = [row["result"] for row in office.audit.rows()]
    assert results == ["시작", "거절이나 오류"] * 2 + ["시작", "함"]


@pytest.mark.parametrize("guests, left, count", [
    (0, 60, 0), (0, 59, 1), (0, 61, 0), (1, 60, 1), (1, 59, 2), (0, -5, 1),
])
def test_edges_of_what_can_be_undone(guests, left, count):
    start = mulpure.NOW + timedelta(minutes=left)
    meeting = {"guests": guests, "starts_at": f"{start:%Y-%m-%d %H:%M}"}
    assert len(why_ask(meeting, JOB.limits, mulpure.NOW)) == count


@pytest.mark.parametrize("name, move, words", [
    ("RQ-10", Move(meeting_id="MT-077", room_id="RM-202"), "예약이 없음"),
    ("RQ-10", Move(meeting_id="MT-999", room_id="RM-202"), "예약이 없음"),
    ("RQ-10", Move(meeting_id="MT-089", room_id="RM-999"), "없는 회의실"),
    ("RQ-10", Move(meeting_id="MT-089", room_id="RM-203"), "못 들어감"),
    ("RQ-10", Move(meeting_id="MT-089", room_id="RM-301"), "예약이 있음"),
    ("RQ-10", INSIDE, ""),
])
def test_impossible_moves(name, move, words):
    problem = why_not(fresh_db(), name, move)
    assert words in problem and bool(words) == bool(problem)


def test_undo_restores_the_room_but_not_the_notices():
    db = fresh_db()
    change = move_now(db, "RQ-09", GUESTS)
    undo(db, change, "E107", 60, LATER)
    assert room_of(db, GUESTS) == "RM-301"
    sent = [row["body"] for row in db.execute(
        "SELECT body FROM room_notices WHERE side = '외부'"
    )]
    assert sent == ["RM-301 -> RM-202"] * 2 + ["되돌림: RM-202 -> RM-301"] * 2
    for sql in ("DELETE FROM room_notices", "UPDATE room_notices SET body=''"):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)
        db.rollback()
    with pytest.raises(ToolError, match="이미 되돌림"):
        undo(db, change, "E107", 60)


def test_undo_has_a_deadline():
    db = fresh_db()
    change = move_now(db, "RQ-10", INSIDE)
    with pytest.raises(ToolError, match="기한"):
        undo(db, change, "E107", 60, LATER + timedelta(minutes=1))
    undo(db, change, "E107", 60, LATER)  # 꼭 60분까지는 됨


def test_undo_stops_if_someone_took_the_room():
    db = fresh_db()
    change = move_now(db, "RQ-10", INSIDE)
    row = read_meeting(db, "MT-089")
    other = db.execute(
        """SELECT meeting_id FROM meetings WHERE starts_at = ?
        AND room_id NOT IN ('RM-301', 'RM-401')""", [row["starts_at"]]
    ).fetchone()["meeting_id"]
    db.execute("UPDATE meetings SET room_id = 'RM-301' WHERE meeting_id = ?",
               [other])
    db.execute("""INSERT INTO room_changes (request_id, meeting_id, old_room,
        new_room, changed_at) VALUES ('RQ-03', ?, '-', 'RM-301', ?)""",
               [other, row["starts_at"]])
    db.commit()
    with pytest.raises(ToolError, match=other):
        undo(db, change, "E107", 60)


def test_undo_stops_if_a_person_booked_the_room():
    """사람이 직접 넣은 예약에는 이동 기록이 없다. 그래도 막는다."""
    db = fresh_db()
    change = move_now(db, "RQ-10", INSIDE)
    db.execute("""INSERT INTO meetings SELECT 'MT-900', title, team,
        'RM-301', starts_at, ends_at, people, needs, booked_on, memo
        FROM meetings WHERE meeting_id = 'MT-089'""")
    db.commit()
    with pytest.raises(ToolError, match="MT-900"):
        undo(db, change, "E107", 60)
    assert room_of(db, INSIDE) == "RM-401"


def test_undo_does_not_override_a_later_move_by_a_person():
    db = fresh_db()
    change = move_now(db, "RQ-10", INSIDE)
    db.execute(
        "UPDATE meetings SET room_id = 'RM-201' WHERE meeting_id = 'MT-089'"
    )
    db.commit()
    with pytest.raises(ToolError, match="RM-201"):
        undo(db, change, "E107", 60)
    assert room_of(db, INSIDE) == "RM-201"


def test_undo_may_bring_back_the_first_clash_and_says_so():
    db = fresh_db()
    change = move_now(db, "RQ-10", INSIDE)
    text = undo(db, change, "E107", 60)
    assert "다시 겹침: MT-088" in text
    assert room_of(db, INSIDE) == room_of(
        db, Move(meeting_id="MT-088", room_id="-")
    ) == "RM-301"


@pytest.mark.parametrize("same_call", [True, False])
async def test_refusal_outlives_a_wider_stage(same_call):
    """거절한 뒤 전체로 넓혀도 그 이동은 하지 않는다."""
    first = Move(meeting_id="MT-028", room_id="RM-201")  # RQ-03, 1층
    office, state, _ = await run("RQ-03", first)
    desk = ApprovalDesk(office.agent_db)
    assert desk.decide(1, False, "E107", "그 방은 쓸 일이 있음")
    script = ["끝"]
    if not same_call:  # 거절을 듣고 같은 이동을 새로 요청함
        state = await tidy_rooms(office, state, ScriptedLLM("알겠음"))
        state = new_request("RQ-03")
        script = [[("read_request", {})],
                  [("move_meeting", first.model_dump())], "끝"]
    office.job = JOB.model_copy(update={"auto": Auto(stage="전체")})
    state = await tidy_rooms(office, state, ScriptedLLM(*script))
    assert state.status == "done"
    assert "그 방은 쓸 일이 있음" in state.finished_calls()[-1][1].text
    assert room_of(office.db, first) == "RM-101"
    assert "위임 기준표" not in [who for _, who in done_by(office)]


async def test_refusal_outlives_the_cleanup_of_old_records():
    """30일이 지나 인자와 까닭을 지운 뒤에도 거절은 남는다."""
    first = Move(meeting_id="MT-028", room_id="RM-201")
    office, state, _ = await run("RQ-03", first)
    ApprovalDesk(office.agent_db).decide(1, False, "E107", "비밀 행사")
    later = datetime.now(UTC) + timedelta(days=40)
    assert tidy(office.agent_db, 30, lambda: later) > 0
    office.job = JOB.model_copy(update={"auto": Auto(stage="전체")})
    llm = ScriptedLLM([("move_meeting", first.model_dump())], "끝")
    state = await tidy_rooms(office, new_request("RQ-03"), llm)
    assert "까닭 기록 없음" in state.finished_calls()[-1][1].text
    assert room_of(office.db, first) == "RM-101"


def test_undo_of_a_deleted_meeting_is_refused():
    db = fresh_db()
    change = move_now(db, "RQ-10", INSIDE)
    db.execute("PRAGMA foreign_keys = OFF")  # 예약만 지워진 경우
    db.execute("DELETE FROM meetings WHERE meeting_id = 'MT-089'")
    db.commit()
    with pytest.raises(ToolError, match="지워진 회의"):
        undo(db, change, "E107", 60)


def test_team_name_cannot_fake_the_approval_screen():
    db = fresh_db()
    db.execute("UPDATE meetings SET team = team || '\n  [확인 끝]'")
    call = ToolCall(id="c", name="move_meeting", args=GUESTS.model_dump())
    policy = room_policy(db, JOB.limits)
    reason = policy.check(call, new_request("RQ-09")).reason
    assert "[확인 끝]" in reason and "\n  [확인 끝]" not in reason


async def test_two_requests_cannot_take_the_same_room(tmp_path):
    path = tmp_path / "shop.db"
    db = fresh_db(path)
    meeting = read_meeting(db, "MT-089")
    db.execute("""INSERT INTO room_requests SELECT 'RQ-99', team, room_id,
        day, message FROM room_requests WHERE request_id = 'RQ-10'""")
    db.commit()

    def move(name, who):
        try:
            return move_now(
                connect(path), name, Move(meeting_id=who, room_id="RM-401")
            )
        except ToolError:
            return None

    done = await asyncio.gather(
        asyncio.to_thread(move, "RQ-10", "MT-089"),
        asyncio.to_thread(move, "RQ-99", "MT-088"),
    )
    assert done.count(None) == 1
    assert taken_by(db, "RM-401", meeting)


async def test_title_never_reaches_the_model():
    reads = [
        [("read_request", {})],
        [("list_bookings", {"room_id": "RM-301", "day": "2026-12-22"})],
        [("list_free_rooms", {"meeting_id": "MT-089"})],
    ]
    office, _, llm = await run("RQ-10", INSIDE, "일부", *reads)
    sent = "".join(one.model_dump_json() for one in llm.requests)
    titles = {row["title"] for row in
              office.db.execute("SELECT title FROM meetings")}
    assert "MT-088" in sent and not any(title in sent for title in titles)
    assert "example.com" not in sent


async def test_commands_work_without_a_model(tmp_path, monkeypatch, capsys):
    table = Path("delegation.toml").read_text(encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    Path("delegation.toml").write_text(table, encoding="utf-8")

    async def call(*words):
        monkeypatch.setattr(sys, "argv", ["rooms", *words])
        await rooms.main()
        return capsys.readouterr().out

    out = await call("start", "RQ-10", "--fake", "MT-089:RM-401")
    assert "변경 1번 MT-089 RM-301 -> RM-401: 옮긴 그대로" in out
    out = await call("undo", "1", "--by", "E107")
    assert "E107이(가) 되돌림" in out
    out = await call("start", "RQ-09", "--fake", "MT-077:RM-202")
    assert "needs_approval" in out
    ApprovalDesk(open_agent_db()).decide(1, True, "E107")
    out = await call("resume", "RQ-09", "--fake", "-")
    assert "보낸 알림(외부 2곳)" in out
