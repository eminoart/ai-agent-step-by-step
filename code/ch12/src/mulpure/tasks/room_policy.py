"""12장: 이 이동을 해도 되는지, 스스로 해도 되는지 코드가 정한다."""

from datetime import datetime
from sqlite3 import Connection

from pydantic import BaseModel

import mulpure
from agentkit.approval import one_line
from agentkit.llm import ToolCall
from agentkit.policy import Decision, Policy
from agentkit.state import RunState

VERSION = "2026-12-01"
CLOCK = "%Y-%m-%d %H:%M"


class Move(BaseModel):
    meeting_id: str
    room_id: str


def read_meeting(db: Connection, meeting_id: str) -> dict | None:
    row = db.execute(
        """SELECT *, (SELECT count(*) FROM attendees
            WHERE meeting_id = meetings.meeting_id AND side = '외부')
            AS guests FROM meetings WHERE meeting_id = ?""",
        [meeting_id],
    ).fetchone()
    return dict(row) if row else None


def minutes_until(clock: str, now: datetime) -> int:
    left = datetime.strptime(clock, CLOCK) - now
    return int(left.total_seconds() // 60)


def why_ask(meeting: dict, limits: dict[str, int], now: datetime) -> list:
    """스스로 하면 안 되는 까닭. 없으면 되돌릴 수 있는 이동이다."""
    reasons = []
    if meeting["guests"] > limits["guests"]:
        reasons.append(
            f"외부 참석자 {meeting['guests']}명에게 나간 알림은 못 거둠"
        )
    left = minutes_until(meeting["starts_at"], now)
    if left < limits["undo_minutes"]:
        reasons.append(
            f"시작까지 {left}분. 되돌릴 시간 {limits['undo_minutes']}분이 "
            "안 됨"
        )
    return reasons


def why_not(db: Connection, request_id: str, move: Move) -> str:
    """누가 승인해도 할 수 없는 이동. 괜찮으면 빈 글."""
    request = db.execute(
        "SELECT * FROM room_requests WHERE request_id = ?", [request_id]
    ).fetchone()
    done = db.execute(
        "SELECT 1 FROM room_changes WHERE request_id = ?", [request_id]
    ).fetchone()
    if done:
        return "이 신청은 이미 처리함"
    meeting = read_meeting(db, move.meeting_id)
    here = (request["room_id"], request["day"])
    if not meeting or here != (
        meeting["room_id"], meeting["starts_at"][:10]
    ):
        return f"{here[1]} {here[0]}에 {move.meeting_id} 예약이 없음"
    room = db.execute(
        "SELECT * FROM rooms WHERE room_id = ?", [move.room_id]
    ).fetchone()
    if room is None:
        return f"없는 회의실: {move.room_id}"
    if room["seats"] < meeting["people"]:
        return f"{room['seats']}석에 {meeting['people']}명은 못 들어감"
    missing = words(meeting["needs"]) - words(room["equipment"])
    if missing:
        return f"{move.room_id}에 없는 장비: {', '.join(sorted(missing))}"
    other = taken_by(db, move.room_id, meeting)
    return f"{move.room_id}은(는) 그 시간에 {other} 예약이 있음" if (
        other
    ) else ""


def words(text: str | None) -> set[str]:
    return set((text or "").split())


def taken_by(db: Connection, room_id: str, meeting: dict) -> str:
    """그 시간에 그 방을 쓰는 회의 하나. 없으면 빈 글."""
    row = db.execute(
        """SELECT meeting_id FROM meetings
        WHERE room_id = ? AND starts_at < ? AND ends_at > ?""",
        [room_id, meeting["ends_at"], meeting["starts_at"]],
    ).fetchone()
    return row["meeting_id"] if row else ""


def room_policy(
    db: Connection, limits: dict[str, int], now: datetime = mulpure.NOW
) -> Policy:
    def check(call: ToolCall, state: RunState) -> Decision:
        move = Move.model_validate(call.args)
        problem = why_not(db, state.meta["request_id"], move)
        if problem:
            return Decision("deny", problem)
        meeting = read_meeting(db, move.meeting_id)
        reasons = why_ask(meeting, limits, now)
        about = (
            f"{one_line(meeting['team'])} 회의 {move.meeting_id}"
            f"({meeting['starts_at']}, {meeting['people']}명)을 "
            f"{meeting['room_id']}에서 {move.room_id}(으)로"
        )
        text = "\n  ".join([about, *reasons])
        return Decision("ask" if reasons else "allow", text)

    return Policy(VERSION, {"move_meeting": check})
