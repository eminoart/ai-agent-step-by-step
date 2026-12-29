"""새 실험의 저장한 응답을 풀어 본다. 결론은 바꾸지 않고 까닭만 찾는다.

모델이 요청한 이동을 확신 점수와 신청의 모양별로 나눠 본다. 끝의 검사는
결과를 본 뒤에 생각한 것이라, 새 신청으로 다시 재기 전에는 제안일 뿐이다.
"""

import asyncio
from collections import Counter
from collections.abc import Sequence

from ch12_rooms import GROUPS, TRIALS
from ch12_setup import Proposal, SureMove, is_right, shadow_attempt
from mulpure.db import fresh_db
from mulpure.tasks.room_policy import read_meeting, why_ask
from mulpure.tasks.rooms import others_in

import mulpure
from agentkit.delegation import load_jobs
from agentkit.evals import Task, load_tasks
from agentkit.recorder import open_recorder

PATH = "recordings/ch12-rooms-confirm.jsonl"
SAYS_MOVED = ("옮겼", "옮겨서", "옮기도록 처리", "이전 완료")
Run = tuple[Task, Proposal, bool]


async def replay(tasks: Sequence[Task], job) -> list[Run]:
    """신청, 모델의 요청, 옮기는 도구를 부른 적이 있는가."""
    runs, found = [], []
    attempt = shadow_attempt(job, found)
    with open_recorder(PATH, live=False) as recorder:
        for task in tasks:
            for trial in range(1, TRIALS + 1):
                llm = recorder.run(f"그림자/{task.id}", trial)
                state, _, _ = await attempt(task, llm)
                called = any(
                    call.name == "move_meeting"
                    for call, _ in state.finished_calls()
                )
                runs.append((task, found[-1], called))
    return runs


def show_scores(runs: Sequence[Run]) -> None:
    scores = {True: Counter(), False: Counter()}
    for task, one, _ in runs:
        if one.move:
            scores[is_right(task, one.move)][one.move.confidence] += 1
    for right, name in ((True, "맞는 이동"), (False, "틀린 이동")):
        found = ", ".join(
            f"{value}점 {count}번"
            for value, count in sorted(scores[right].items())
        )
        print(f"  {name} {scores[right].total()}번: {found}")


def show_wrong(runs: Sequence[Run]) -> None:
    seen = Counter()
    for task, one, _ in runs:
        why = "맞는 회의, 틀린 방"
        if one.move.meeting_id != task.expect["move"]:
            why = "다른 회의를 옮김"
        if task.expect["move"] is None:
            why = "옮기지 않아야 함"
        seen[task.group, task.kind, why, task.id] += 1
    for (group, kind, why, one), count in seen.items():
        print(f"  {one} {group}({kind}): {why} {count}/{TRIALS}")


def second_look(db, move: SureMove) -> str:
    """제안하는 검사. 겹침과 예약일은 표에 있어 코드가 볼 수 있다."""
    meeting = read_meeting(db, move.meeting_id)
    others = [
        read_meeting(db, one)
        for one in others_in(db, meeting["room_id"], meeting)
    ]
    if not others:
        return "겹친 예약이 없음"

    def order(one: dict) -> tuple:  # 손님 없는 회의, 나중 예약이 먼저
        return one["guests"] == 0, one["booked_on"]

    if any(order(other) > order(meeting) for other in others):
        return "규칙으로는 다른 회의가 먼저임"
    return ""


def show_check(runs: Sequence[Run], db) -> None:
    marks = {True: Counter(), False: Counter()}
    for task, one, _ in runs:
        why = second_look(db, one.move) or "걸리지 않음"
        marks[is_right(task, one.move)][why] += 1
    for right, name in ((False, "틀린 이동"), (True, "맞는 이동")):
        print(f"  {name} {marks[right].total()}번: " + ", ".join(
            f"{why} {count}" for why, count in marks[right].most_common()
        ))


def show_claims(runs: Sequence[Run]) -> None:
    """옮기지 않았는데 옮겼다고 답한 실행을 신청별로 센다."""
    quiet = [run for run in runs if run[1].move is None]
    false = [
        run for run in quiet
        if any(word in run[1].answer for word in SAYS_MOVED)
    ]
    print(f"  옮기지 않은 실행 {len(quiet)}번 가운데 "
          f"옮겼다고 답한 것 {len(false)}번")
    print(f"  그 가운데 옮기는 도구를 부르기는 한 것 "
          f"{sum(called for _, _, called in false)}번")
    seen = Counter((task.id, task.kind) for task, _, _ in false)
    for (one, kind), count in seen.items():
        print(f"    {one}({kind}): {count}/{TRIALS}")


async def main() -> None:
    tasks = load_tasks("evals/rooms-confirm.jsonl")
    job, db = load_jobs()["rooms"], fresh_db()
    runs = await replay(tasks, job)
    moved = [run for run in runs if run[1].move]
    alone = [  # '되돌릴 수 있으면'이 스스로 한 이동. 등록이 맞는 신청만
        run for run in moved if run[0].group in GROUPS and not why_ask(
            read_meeting(db, run[1].move.meeting_id), job.limits,
            mulpure.NOW,
        )
    ]
    wrong = [run for run in alone if not is_right(run[0], run[1].move)]
    print("# 모델이 매긴 확신 점수(신청 60개 모두)")
    show_scores(runs)
    print(f"\n# 스스로 실행한 {len(alone)}번 가운데 틀린 이동 "
          f"{len(wrong)}번")
    show_wrong(wrong)
    print("\n# 제안하는 검사를 넣었다면(결과를 본 뒤 만든 규칙)")
    show_check(alone, db)
    print("\n# 옮겼다는 답이 사실이 아닌 실행")
    show_claims(runs)


if __name__ == "__main__":
    asyncio.run(main())
