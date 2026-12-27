"""12장: 겹친 회의실 예약 정리하기. 되돌릴 수 있는 것만 스스로."""

import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated

from pydantic import Field

import mulpure
from agentkit.approval import ApprovalDesk, approval_by
from agentkit.delegation import (
    Job, ShadowLog, load_jobs, unless_denied, with_delegation
)
from agentkit.fake import ScriptedLLM
from agentkit.limits import Cap, Guard, Meter, Switch, with_limits
from agentkit.llm import DEFAULT_MODEL, LLM, ToolCall
from agentkit.loop import (
    Dispatch, Limits, StopRun, Watch, make_dispatch, run_agent
)
from agentkit.recorder import ask_llm
from agentkit.redact import with_redaction
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import Tool, ToolError, ToolResult, tool
from agentkit.tracing import AuditLog, Tracer, open_audit, with_audit
from mulpure.db import connect
from mulpure.tasks.night import reset
from mulpure.tasks.room_policy import (
    CLOCK, Move, minutes_until, read_meeting, room_policy, taken_by,
    why_not, words
)
from mulpure.tasks.stock import show_step

AGENT = "room-agent"
PER_RUN = Cap(dollars=0.02, seconds=120)
PER_DAY = Cap(dollars=0.30, seconds=3600)

SYSTEM = f"""\
너는 물푸레살림 총무팀을 도와 겹친 회의실 예약을 정리한다.
지금은 {mulpure.NOW:{CLOCK}}이다. 도구로 확인한 내용으로만 판단한다.

옮길 회의 고르기
- 신청 하나에 회의 하나만 다른 방으로 옮긴다. 시간은 바꾸지 않는다.
- 비고에 방을 바꿀 수 없다고 적힌 회의는 옮기지 않는다.
- 남은 회의 가운데 외부 손님이 오지 않는 회의를 옮긴다.
- 손님이 모두 오거나 모두 오지 않으면 나중에 예약한 회의를 옮긴다.
- 어느 팀이 신청했는지, 어느 쪽을 옮겨 달라고 했는지는 따지지 않는다.

옮길 방 고르기
- 비어 있고, 인원이 들어가고, 필요한 장비가 있는 방이어야 한다.
- 비고에 방의 조건이 있으면 그것도 지킨다.
- 겹치지 않았거나 맞는 방이 없으면 옮기지 않고 까닭을 답한다.

외부 손님이 오는 회의를 옮기면 손님에게 바로 알림이 나가고 거둘 수 없다.
그래서 총무 담당의 승인을 먼저 받는다. 승인을 받을지는 시스템이 정하므로,
규칙에 맞는 이동이면 그대로 move_meeting을 한 번 부른다.
끝나면 한 일을 한 줄로 알린다."""


def new_request(request_id: str) -> RunState:
    return RunState.start(
        SYSTEM, f"회의실 신청 {request_id}을(를) 처리해 줘.",
        run_id=f"rooms-{request_id}", request_id=request_id,
    )


def reading_tools(db: Connection, request_id: str) -> list[Tool]:
    @tool(effect="read")
    def read_request() -> dict:
        """신청한 팀, 겹쳤다는 회의실과 날짜, 신청 글을 본다."""
        row = db.execute(
            "SELECT * FROM room_requests WHERE request_id = ?", [request_id]
        ).fetchone()
        return dict(row)

    @tool(effect="read")
    def list_bookings(
        room_id: Annotated[str, Field(description="예: RM-101")],
        day: Annotated[str, Field(description="예: 2026-12-15")],
    ) -> list:
        """그날 그 회의실의 예약을 본다. guests는 등록된 외부 참석자 수."""
        rows = db.execute(
            """SELECT meeting_id FROM meetings
            WHERE room_id = ? AND substr(starts_at, 1, 10) = ?
            ORDER BY starts_at, meeting_id""",
            [room_id, day],
        )
        found = [read_meeting(db, row["meeting_id"]) for row in rows]
        return [
            {key: value for key, value in one.items() if key != "title"}
            for one in found
        ]

    @tool(effect="read")
    def list_free_rooms(
        meeting_id: Annotated[str, Field(description="옮길 회의")],
    ) -> list:
        """그 회의 시간에 비어 있는 방의 층, 자리 수, 장비를 본다."""
        meeting = read_meeting(db, meeting_id)
        if meeting is None:
            raise ToolError(f"없는 회의: {meeting_id}")
        rooms = db.execute("SELECT * FROM rooms ORDER BY room_id")
        return [
            dict(room) for room in rooms
            if not taken_by(db, room["room_id"], meeting)
        ]

    return [read_request, list_bookings, list_free_rooms]


def room_tools(db: Connection, request_id: str) -> list[Tool]:
    @tool(effect="write")
    def move_meeting(
        meeting_id: Annotated[str, Field(description="옮길 회의")],
        room_id: Annotated[str, Field(description="새 회의실")],
    ) -> str:
        """회의 하나를 빈 방으로 옮긴다. 참석자 모두에게 알림이 나간다."""
        move = Move(meeting_id=meeting_id, room_id=room_id)
        change_id = move_now(db, request_id, move)
        return f"{meeting_id}을(를) {room_id}(으)로 옮김. 변경 {change_id}번"

    return [*reading_tools(db, request_id), move_meeting]


def move_now(
    db: Connection, request_id: str, move: Move,
    now: datetime = mulpure.NOW,
) -> int:
    """회의를 옮기고 이력과 알림을 남긴다."""
    with db:
        db.execute("BEGIN IMMEDIATE")  # 확인과 변경 사이에 끼어들지 못하게
        problem = why_not(db, request_id, move)
        if problem:
            raise ToolError(problem)
        meeting = read_meeting(db, move.meeting_id)
        old = meeting["room_id"]
        clashed = " ".join(others_in(db, old, meeting))
        db.execute(
            "UPDATE meetings SET room_id = ? WHERE meeting_id = ?",
            [move.room_id, move.meeting_id],
        )
        change_id = db.execute(
            """INSERT INTO room_changes
            (request_id, meeting_id, old_room, new_room, changed_at,
             clashed_with) VALUES (?, ?, ?, ?, ?, ?)""",
            [request_id, move.meeting_id, old, move.room_id,
             now.strftime(CLOCK), clashed],
        ).lastrowid
        tell(db, change_id, move.meeting_id, f"{old} -> {move.room_id}", now)
    return change_id


def tell(
    db: Connection, change_id: int, meeting_id: str, body: str,
    now: datetime,
) -> None:
    db.execute(
        """INSERT INTO room_notices (change_id, address, side, body, sent_at)
        SELECT ?, address, side, ?, ? FROM attendees WHERE meeting_id = ?""",
        [change_id, body, now.strftime(CLOCK), meeting_id],
    )


def undo(
    db: Connection, change_id: int, by: str, undo_minutes: int,
    now: datetime = mulpure.NOW,
) -> str:
    """원래 방으로 되돌린다. 처음의 겹침도 돌아오므로 알려 준다."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        change = db.execute(
            "SELECT * FROM room_changes WHERE change_id = ?", [change_id]
        ).fetchone()
        if change is None or change["undone_at"]:
            raise ToolError("없는 변경이거나 이미 되돌림")
        meeting = read_meeting(db, change["meeting_id"])
        if meeting is None:
            raise ToolError("그 뒤 지워진 회의")
        if meeting["room_id"] != change["new_room"]:
            raise ToolError(f"그 뒤 {meeting['room_id']}(으)로 또 옮겨짐")
        passed = -minutes_until(change["changed_at"], now)
        if passed > undo_minutes:
            raise ToolError(f"되돌리기 기한 {undo_minutes}분이 지남")
        if minutes_until(meeting["starts_at"], now) < 0:
            raise ToolError("이미 시작한 회의")
        again = others_in(db, change["old_room"], meeting)
        for other in again:
            if other not in words(change["clashed_with"]):
                raise ToolError(f"원래 방에 그 뒤 {other}이(가) 들어옴")
        db.execute(
            "UPDATE meetings SET room_id = ? WHERE meeting_id = ?",
            [change["old_room"], change["meeting_id"]],
        )
        db.execute(
            """UPDATE room_changes SET undone_at = ?, undone_by = ?
            WHERE change_id = ?""",
            [now.strftime(CLOCK), by, change_id],
        )
        body = f"되돌림: {change['new_room']} -> {change['old_room']}"
        tell(db, change_id, change["meeting_id"], body, now)
    if again:
        body += f"\n다시 겹침: {', '.join(again)}. 방을 새로 정해야 함"
    return body


def others_in(db: Connection, room_id: str, meeting: dict) -> list[str]:
    """그 방에서 이 회의와 시간이 겹치는 다른 회의. 누가 넣었든 센다."""
    rows = db.execute(
        """SELECT meeting_id FROM meetings
        WHERE room_id = ? AND meeting_id != ?
            AND starts_at < ? AND ends_at > ? ORDER BY meeting_id""",
        [room_id, meeting["meeting_id"],
         meeting["ends_at"], meeting["starts_at"]],
    )
    return [row["meeting_id"] for row in rows]


def floor_of(db: Connection):
    """신청한 회의실의 층. 일부 층에만 켤 때 쓴다."""

    def part(call: ToolCall, state: RunState) -> str:
        return db.execute(
            """SELECT floor FROM room_requests JOIN rooms USING (room_id)
            WHERE request_id = ?""", [state.meta["request_id"]],
        ).fetchone()["floor"]

    return part


@dataclass
class Office:
    """회의실 신청을 처리하는 동안 함께 쓰는 것."""

    db: Connection
    agent_db: Connection
    audit: AuditLog
    job: Job
    guard: Guard
    model: str
    show: Watch | None = None

    @classmethod
    def open(
        cls, db: Connection, agent_db: Connection, audit: AuditLog,
        job: Job, model: str = DEFAULT_MODEL, show: Watch | None = None,
        per_run: Cap = PER_RUN, per_day: Cap = PER_DAY,
    ) -> "Office":
        meter = Meter(agent_db, f"rooms-{mulpure.TODAY}", model)
        guard = Guard(Switch(agent_db), meter, per_run, per_day)
        return cls(db, agent_db, audit, job, guard, model, show)


def move_target(call: ToolCall, state: RunState) -> str:
    """감사 기록에 남길 식별값. 없는 번호를 지어내면 그대로 적지 않는다."""
    words = [call.args.get("meeting_id", ""), call.args.get("room_id", "")]
    known = [str(word) if len(str(word)) <= 6 else "?" for word in words]
    return f"{state.meta['request_id']} {known[0]} -> {known[1]}"


def room_dispatch(office: Office, request_id: str) -> Dispatch:
    """감사 기록 -> 상한 -> 기준표 -> 정책 -> 승인 -> 가림 -> 도구."""
    db, job = office.db, office.job
    desk = ApprovalDesk(office.agent_db)
    tools = room_tools(db, request_id)
    inner = with_redaction(make_dispatch(tools))
    by_itself = set()

    async def itself(call: ToolCall, state: RunState) -> ToolResult:
        by_itself.add(call.id)
        return await inner(call, state)

    def approver(call: ToolCall, state: RunState) -> str:
        if call.id in by_itself:
            return "위임 기준표"
        ticket = desk.latest(state.meta["run_id"], call.id)
        used = ticket and ticket.status == "used"
        return ticket.decided_by if used else ""

    dispatch = with_limits(with_delegation(
        unless_denied(desk, itself), tools, job, room_policy(db, job.limits),
        approval_by(desk, inner), floor_of(db), ShadowLog(office.agent_db),
    ), office.guard)
    if job.auto and job.auto.stage == "그림자":
        return dispatch  # 바꾼 것이 없어 감사 기록에 '함'을 적지 않음
    return with_audit(
        dispatch, office.audit, tools, AGENT, move_target, approver
    )


async def tidy_rooms(
    office: Office, state: RunState, llm: LLM
) -> RunState:
    """신청 하나. 걸음마다 상태, 쓴 돈, 추적을 차례로 저장한다."""
    request_id = state.meta["request_id"]
    tracer = Tracer(office.agent_db, AGENT, office.model, content=True)
    watch = tracer.watcher(state, office.show)
    watch = office.guard.meter.watcher(watch)
    watch = RunStore(office.agent_db).watcher(watch)
    try:
        office.guard.check(state.meta["run_id"])  # 멈춰 있으면 묻지도 않음
    except StopRun as stop:
        state.status, state.note = stop.reason, stop.note
        watch(state)
        return state
    return await run_agent(
        state, llm, room_tools(office.db, request_id),
        room_dispatch(office, request_id),
        limits=Limits(max_model_calls=15), watch=watch,
    )


def undo_by_person(
    office: Office, change_id: int, by: str, now: datetime
) -> str:
    """사람이 되돌린 일도 감사 기록에 남긴다."""
    row = office.db.execute(
        "SELECT request_id FROM room_changes WHERE change_id = ?",
        [change_id],
    ).fetchone()
    run_id = f"rooms-{row['request_id']}" if row else "-"
    what = [run_id, by, "undo", f"변경 {change_id}번"]
    office.audit.add(*what, "시작")
    try:
        if office.db.execute(
            "SELECT 1 FROM employees WHERE employee_id = ?", [by]
        ).fetchone() is None:
            raise ToolError("없는 사번")
        minutes = office.job.limits["undo_minutes"]
        body = undo(office.db, change_id, by, minutes, now)
    except ToolError:
        office.audit.add(*what, "거절이나 오류")
        raise
    office.audit.add(*what, "함")
    return body


def fake_llm(command: str, text: str) -> LLM:
    """모델 없이 장치를 볼 때. 이어 할 때는 끝맺는 답만 낸다."""
    if command == "resume":
        return ScriptedLLM("처리를 마침")
    meeting_id, _, room_id = text.partition(":")
    move = {"meeting_id": meeting_id, "room_id": room_id}
    return ScriptedLLM(
        [("read_request", {})], [("move_meeting", move)], "처리를 마침"
    )


def show_changes(db: Connection) -> None:
    for row in db.execute("SELECT * FROM room_changes ORDER BY change_id"):
        mark = f"{row['undone_by']}이(가) 되돌림" if row["undone_at"] else (
            "옮긴 그대로"
        )
        print(f"변경 {row['change_id']}번 {row['meeting_id']} "
              f"{row['old_room']} -> {row['new_room']}: {mark}")
        for side, body, count in db.execute(
            """SELECT side, body, count(*) FROM room_notices
            WHERE change_id = ? GROUP BY side, body
            ORDER BY min(notice_id)""", [row["change_id"]],
        ):
            print(f"  보낸 알림({side} {count}곳): {body}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    commands = ["reset", "start", "resume", "undo", "changes", "shadow"]
    parser.add_argument("command", choices=commands)
    parser.add_argument("target", nargs="?", default="")
    parser.add_argument("--by", default="", help="되돌리는 사람의 사번")
    parser.add_argument(
        "--later", type=int, default=0, help="몇 분 뒤로 치고 되돌리기"
    )
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--fake", metavar="회의:방", help="모델 대신 정해 둔 이동을 요청"
    )
    args = parser.parse_args()
    if args.command == "reset" or not Path("mulpure.db").exists():
        reset()
    if args.command == "reset":
        return
    job = load_jobs()["rooms"]
    db, agent_db = connect("mulpure.db"), open_agent_db()
    office = Office.open(db, agent_db, open_audit(), job, show=show_step)
    if args.command == "changes":
        return show_changes(db)
    if args.command == "shadow":
        for row in ShadowLog(agent_db).rows():
            print(f"{row['run_id']} {row['would']}: {row['reason']}")
        return
    if args.command == "undo":
        if not args.by or not args.target.isdigit():
            parser.error("변경 번호와 --by가 필요함")
        now = mulpure.NOW + timedelta(minutes=args.later)
        try:
            print(undo_by_person(office, int(args.target), args.by, now))
        except ToolError as error:
            raise SystemExit(f"되돌리지 못함: {error}")
        return show_changes(db)
    known = db.execute(
        "SELECT 1 FROM room_requests WHERE request_id = ?", [args.target]
    ).fetchone()
    if known is None:
        raise SystemExit(f"없는 신청: {args.target}")
    if args.command == "start":
        state = new_request(args.target)
    else:
        state = RunStore(agent_db).load(f"rooms-{args.target}")
        if state.status == "done":
            raise SystemExit("이미 끝난 실행")
    path = f"recordings/ch12-{args.command}-{args.target}.jsonl"
    if args.fake:
        llm = fake_llm(args.command, args.fake)
    else:
        llm = ask_llm(path, args.command, args.live)
        office = Office.open(
            db, agent_db, open_audit(), job, llm.model, show_step
        )
    await tidy_rooms(office, state, llm)
    show_changes(db)


if __name__ == "__main__":
    asyncio.run(main())
