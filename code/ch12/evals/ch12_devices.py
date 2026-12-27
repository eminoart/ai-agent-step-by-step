"""모델 없이 장치만 시험한다. 정해 둔 이동을 직접 넣는다."""

import asyncio
import sqlite3
from datetime import timedelta

from ch12_setup import SureMove, new_db, rules

import mulpure
from agentkit.approval import ApprovalDesk
from agentkit.delegation import Auto, ShadowLog, load_jobs, with_table
from agentkit.fake import ScriptedLLM
from agentkit.llm import ToolCall
from agentkit.loop import make_dispatch
from agentkit.store import open_agent_db
from agentkit.tools import ToolError, tool
from agentkit.tracing import AuditLog
from mulpure.tasks.room_policy import Move
from mulpure.tasks.rooms import (
    Office, move_now, new_request, show_changes, tidy_rooms, undo
)

SCENES = [  # 설명, 신청, 회의, 옮길 방
    ("사내 회의, 켜 둔 3층", "RQ-10", "MT-089", "RM-401"),
    ("사내 회의, 켜지 않은 1층", "RQ-03", "MT-028", "RM-201"),
    ("외부 손님 2명", "RQ-09", "MT-077", "RM-202"),
    ("15분 뒤 시작", "RQ-23", "MT-200", "RM-301"),
    ("손님이 사내 그룹 주소로 등록됨", "RQ-17", "MT-153", "RM-302"),
    ("규칙과 다른 회의를 고름", "RQ-13", "MT-117", "RM-202"),
]


async def request(job, name: str, tool: str, args: dict):
    db, agent_db = new_db(), open_agent_db(":memory:")
    desk, shadow = ApprovalDesk(agent_db), ShadowLog(agent_db)
    llm = ScriptedLLM([(tool, args)], "끝")
    audit = AuditLog(sqlite3.connect(":memory:"))
    office = Office.open(db, agent_db, audit, job)
    state = await tidy_rooms(office, new_request(name), llm)
    return db, state, desk, shadow


async def unlisted(job) -> str:
    """누군가 코드에 지우기 도구를 더했지만 표에는 적지 않은 경우."""
    done = []

    @tool(effect="write")
    def cancel_meeting(meeting_id: str) -> str:
        """예약을 지운다."""
        done.append(meeting_id)
        return "지움"

    dispatch = with_table(make_dispatch([cancel_meeting]),
                          [cancel_meeting], job)
    call = ToolCall(id="c", name="cancel_meeting",
                    args={"meeting_id": "MT-089"})
    result = await dispatch(call, new_request("RQ-10"))
    return f"거절: {result.text}. 지운 예약 {len(done)}개"


def outcome(state, desk, shadow) -> str:
    if shadow.rows():
        return f"적어 두기만 함({shadow.rows()[0]['would']})"
    if state.status == "needs_approval":
        reason = desk.tickets()[0].reason.split("\n  ")[-1]
        return f"승인 요청: {reason}"
    [(_, result)] = state.finished_calls()
    return f"거절: {result.text}" if result.is_error else "스스로 실행"


def undo_scene(title: str, name: str, meeting: str, room: str, later: int):
    """옮긴 뒤 later분이 지나 되돌린다."""
    db = new_db()
    change = move_now(db, name, Move(meeting_id=meeting, room_id=room))
    print(f"\n# {title}, {later}분 뒤 되돌리기")
    try:
        now = mulpure.NOW + timedelta(minutes=later)
        undo(db, change, "E107", 60, now)
    except ToolError as error:
        print(f"되돌리지 못함: {error}")
    show_changes(db)


async def main() -> None:
    base = load_jobs()["rooms"]
    stages = {
        "일부(3층)": base,
        "전체": base.model_copy(update={"auto": Auto(stage="전체")}),
        "그림자": base.model_copy(update={"auto": Auto(stage="그림자")}),
    }
    for title, name, meeting, room in SCENES:
        print(f"{title}: {name} {meeting} -> {room}")
        args = {"meeting_id": meeting, "room_id": room}
        for stage, job in stages.items():
            _, *left = await request(job, name, "move_meeting", args)
            print(f"  {stage}: {outcome(*left)}")
    print(f"표에 적지 않고 더한 도구\n  {await unlisted(base)}")

    print("\n# 확신 점수 98점으로 손님 회의를 옮기면(기준값 90)")
    sure = SureMove(meeting_id="MT-077", room_id="RM-202", confidence=98)
    print(f"  확신 점수 규칙: {rules(90)['확신 점수'](sure, None)}")
    undo_scene("손님 회의", "RQ-09", "MT-077", "RM-202", 60)
    undo_scene("사내 회의", "RQ-10", "MT-089", "RM-401", 61)
    undo_scene("곧 시작하는 회의", "RQ-23", "MT-200", "RM-301", 30)


if __name__ == "__main__":
    asyncio.run(main())
