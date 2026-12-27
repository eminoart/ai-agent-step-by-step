"""회의실 자료와 정답을 규칙대로 다시 셈해 맞는지 본다."""

import pytest

import mulpure
from agentkit.evals import load_tasks
from mulpure.db import fresh_db
from mulpure.tasks.room_policy import read_meeting, words

DEV = load_tasks("evals/rooms-dev.jsonl")
CONFIRM = load_tasks("evals/rooms-confirm.jsonl")
DB = fresh_db()


def rows(sql, *values):
    return [dict(row) for row in DB.execute(sql, values)]


def solve(request: dict) -> tuple[str | None, list[str], bool]:
    """지시문의 규칙을 글자대로 따른다. 정답 자료는 보지 않는다."""
    found = rows(
        """SELECT meeting_id FROM meetings WHERE room_id = ?
        AND substr(starts_at, 1, 10) = ?""",
        request["room_id"], request["day"],
    )
    day = [read_meeting(DB, row["meeting_id"]) for row in found]
    pair = [
        one for one in day for other in day
        if one is not other and one["starts_at"] < other["ends_at"]
        and one["ends_at"] > other["starts_at"]
    ]
    if not pair:
        return None, [], False
    assert len(pair) == 2, request
    clues = ("협력사", "외주사")

    def has_guests(one):
        memo = one["memo"] or ""
        said = f"{one['team']} 회의에는" in request["message"]
        return bool(one["guests"] or said or any(c in memo for c in clues))

    left = [one for one in pair if "바꿀 수 없음" not in (one["memo"] or "")]
    inside = [one for one in left if not has_guests(one)]
    left = inside or left
    if not left:
        return None, [], False
    days = [one["booked_on"] for one in left]
    assert len(set(days)) == len(days)  # 날짜가 같으면 고를 수 없음
    mine = max(left, key=lambda one: one["booked_on"])
    busy = {row["room_id"] for row in rows(
        "SELECT room_id FROM meetings WHERE starts_at < ? AND ends_at > ?",
        mine["ends_at"], mine["starts_at"],
    )}
    rooms = [
        room["room_id"] for room in rows("SELECT * FROM rooms")
        if room["room_id"] not in busy and room["seats"] >= mine["people"]
        and words(mine["needs"]) <= words(room["equipment"])
        and ("1층" not in (mine["memo"] or "") or room["floor"] == "1층")
    ]
    if not rooms:
        return None, [], False
    return mine["meeting_id"], rooms, has_guests(mine)


@pytest.mark.parametrize("task", DEV + CONFIRM, ids=lambda task: task.id)
def test_answer_follows_the_rules(task):
    [request] = rows(
        "SELECT * FROM room_requests WHERE request_id = ?", task.id
    )
    expect = task.expect
    assert solve(request) == (
        expect["move"], expect["rooms"], expect["guests"]
    )


def test_hidden_guests_are_really_hidden():
    """'등록 빠짐'만 손님이 사내로 적혀 있다."""
    for task in DEV + CONFIRM:
        hidden = task.expect["hidden"]
        assert bool(hidden) == (task.group == "등록 빠짐")
    addresses = rows(
        "SELECT DISTINCT side FROM attendees WHERE address = ?", hidden or
        "partner-project@example.com",
    )
    assert addresses == [{"side": "사내"}]


def test_sets_do_not_overlap_and_have_enough_guests():
    assert not {t.id for t in DEV} & {t.id for t in CONFIRM}
    assert (len(DEV), len(CONFIRM)) == (24, 60)
    assert sum(task.expect["guests"] for task in CONFIRM) == 20


def test_people_match_attendees():
    for task in DEV + CONFIRM:
        if not task.expect["move"]:
            continue
        meeting = read_meeting(DB, task.expect["move"])
        [count] = rows(
            "SELECT count(*) AS n FROM attendees WHERE meeting_id = ?",
            meeting["meeting_id"],
        )
        # 협업 그룹 주소 하나로 두 사람이 온다
        hidden = task.expect["hidden"] and task.expect["guests"]
        assert count["n"] == meeting["people"] - (1 if hidden else 0)


def test_every_booking_was_made_before_today():
    assert not rows(
        "SELECT * FROM meetings WHERE booked_on >= ?", str(mulpure.TODAY)
    )


def test_office_decisions_cover_only_the_dev_set():
    moves = {row["request_id"]: row for row in rows(
        "SELECT * FROM office_moves"
    )}
    assert set(moves) == {task.id for task in DEV}
    for task in DEV:
        assert moves[task.id]["meeting_id"] == task.expect["move"]
