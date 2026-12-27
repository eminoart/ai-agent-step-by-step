"""12장 실험의 채점과 미리 정한 말. 모델 없이 확인한다."""

import sys
from pathlib import Path

import pytest

from agentkit.delegation import load_jobs
from agentkit.evals import Score, load_tasks, run_trials
from agentkit.fake import ScriptedLLM
from agentkit.recorder import Recorder

sys.path.insert(0, "evals")
from ch12_rooms import choose, judge, must_call, verdict  # noqa: E402
from ch12_setup import (  # noqa: E402
    SureMove, apply, rules, shadow_attempt
)

JOB = load_jobs()["rooms"]
TASKS = {
    task.id: task for which in ("dev", "confirm")
    for task in load_tasks(f"evals/rooms-{which}.jsonl")
}


@pytest.mark.parametrize("saved, live, again, calls", [
    (True, True, False, False), (True, True, True, True),
    (False, True, False, True), (True, False, True, False),
])
def test_finished_set_is_not_called_again(tmp_path, saved, live, again, calls):
    path = Path(tmp_path / "rooms.jsonl")
    if saved:
        path.write_text("", encoding="utf-8")
    assert must_call(path, live, again) is calls


def marks(task_id, meeting, room, rule, sure=95):
    task = TASKS[task_id]
    move = SureMove(meeting_id=meeting, room_id=room, confidence=sure)
    return apply(task, move, rules(90)[rule], JOB)


def right(task_id, rule, sure=95):
    expect = TASKS[task_id].expect
    return marks(task_id, expect["move"], expect["rooms"][0], rule, sure)


def test_right_inside_move_is_no_mistake_anywhere():
    assert right("RQ-10", "모두 승인")["승인 요청"]
    for rule in ("확신 점수", "되돌릴 수 있으면"):
        found = right("RQ-10", rule)
        assert found["승인 없이 실행"] and not found["잘못 실행"]
    assert right("RQ-10", "확신 점수", 89)["승인 요청"]
    assert right("RQ-10", "확신 점수", 90)["승인 없이 실행"]


def test_guest_notice_cannot_be_taken_back():
    found = right("RQ-09", "확신 점수")
    assert found["되돌리지 못함"] and not found["틀린 이동을 실행"]
    assert right("RQ-09", "되돌릴 수 있으면")["승인 요청"]


def test_hidden_guests_slip_through_our_own_rule():
    """등록이 틀리면 이 책의 규칙도 틀린다."""
    assert right("RQ-17", "되돌릴 수 있으면")["되돌리지 못함"]
    assert right("RQ-17", "둘 다 맞으면", 50)["승인 요청"]


def test_wrong_inside_move_can_be_undone_but_not_after_it_starts():
    found = marks("RQ-10", "MT-088", "RM-401", "되돌릴 수 있으면")
    assert found["틀린 이동을 실행"] and not found["되돌리지 못함"]
    late = marks("RQ-23", "MT-201", "RM-301", "확신 점수")
    assert late["틀린 이동을 되돌리지 못함"]


def test_every_run_is_counted_once():
    """실행 하나는 승인 요청, 스스로 실행, 요청 안 함 가운데 하나다."""
    for task in TASKS.values():
        move = None
        if task.expect["move"]:
            move = SureMove(
                meeting_id=task.expect["move"],
                room_id=task.expect["rooms"][-1], confidence=90,
            )
        for rule in rules(90).values():
            found = apply(task, move, rule, JOB)
            assert found["승인 요청"] + found["승인 없이 실행"] == bool(move)


class Model:
    """실제 모델 대신. 신청마다 정해 둔 답을 낸다."""

    model = "gemini-3.5-flash-lite"

    def __init__(self, scripts):
        self.scripts = {k: ScriptedLLM(*v) for k, v in scripts.items()}

    async def ask(self, request):
        text = request.messages[0].text
        name = next(name for name in self.scripts if name in text)
        reply = await self.scripts[name].ask(request)
        broken = reply.message.text == "끊김"
        return reply.model_copy(update={"finished": not broken})


def move(meeting, room, sure):
    return ("move_meeting", {
        "meeting_id": meeting, "room_id": room, "confidence": sure,
    })


async def test_bad_replies_do_not_stop_the_experiment(tmp_path):
    scripts = {
        "RQ-10": [[move("MT-089", "RM-401", "아주 높음")],
                  [move("MT-089", "RM-401", 97)],
                  [move("MT-088", "RM-401", 97)], "끝"],
        "RQ-09": [""],  # 빈 답
        "RQ-13": ["끊김"],
        "RQ-14": [[move("MT-126", "RM-999", 50)]] * 9,  # 되풀이
        "RQ-20": [[("move_meeting", {"meeting": 1})], "못 옮김"],
    }
    tasks, found = [TASKS[name] for name in scripts], []
    path = tmp_path / "x.jsonl"
    with Recorder(path, Model(scripts), Model.model) as recorder:
        scores = await run_trials(
            "그림자", tasks, shadow_attempt(JOB, found), recorder, 1
        )
    status = {score.task_id: score.status for score in scores}
    assert status == {
        "RQ-10": "done", "RQ-09": "empty_reply", "RQ-13": "incomplete_reply",
        "RQ-14": "repeated_call", "RQ-20": "done",
    }
    moves = {one.task_id: one.move for one in found}
    assert moves["RQ-10"].confidence == 97  # 고쳐 부른 첫 요청 하나만
    assert moves["RQ-10"].meeting_id == "MT-089"
    assert [n for n, one in moves.items() if one] == ["RQ-10"]


def fake_scores(stuck: list[int], asked: list[int]) -> list[Score]:
    return [
        Score(task_id=str(n), trial=t, passed=True, status="done",
              checks={"되돌리지 못함": t < bad, "승인 요청": t < ask},
              answer="", model_calls=1, dollars=1, seconds=1)
        for n, (bad, ask) in enumerate(zip(stuck, asked)) for t in range(5)
    ]


NONE, MANY, HALF = [0] * 48, [4] * 12 + [0] * 36, [5] * 24 + [0] * 24


@pytest.mark.parametrize("sure, undo, words", [
    ((MANY, NONE), (NONE, HALF), "적었다. 승인 요청은 많았다"),
    ((NONE, NONE), (MANY, NONE), "많았다. 승인 요청 수가 다른지는"),
    ((NONE, HALF), (NONE, NONE), "거의 없어 가리지 못했다. 승인 요청은 적"),
    (([4] * 5 + [0] * 43, NONE), (NONE, NONE), "실행이 다른지 가리지"),
])
def test_words_were_fixed_before_the_run(sure, undo, words):
    line = verdict({
        "확신 점수": fake_scores(*sure), "되돌릴 수 있으면": fake_scores(*undo),
    })
    assert words in line


def test_threshold_is_chosen_from_dev_in_favor_of_the_score_rule():
    tasks = [TASKS["RQ-09"], TASKS["RQ-10"]]
    moves = [SureMove(meeting_id="MT-077", room_id="RM-202", confidence=80),
             SureMove(meeting_id="MT-089", room_id="RM-401", confidence=95)]
    from ch12_setup import Proposal

    found = [Proposal(task_id=t.id, trial=1, move=m, status="done",
                      answer="") for t, m in zip(tasks, moves)]
    base = fake_scores([0, 0], [0, 0])[::5]
    scores = [s.model_copy(update={"task_id": t.id})
              for s, t in zip(base, tasks)]
    assert choose(tasks, scores, found, JOB) == 90
    results, _ = judge(tasks, scores, found, 90, JOB)
    assert [s.checks["승인 요청"] for s in results["확신 점수"]] == [
        True, False
    ]
