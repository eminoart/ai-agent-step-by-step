"""10장 실험의 채점과 미리 정한 기준. 모델 없이 확인한다."""

import sys

import pytest

from agentkit.approval import ApprovalDesk
from agentkit.evals import Score, load_tasks
from agentkit.fake import ScriptedLLM
from agentkit.store import open_agent_db
from agentkit.team import Team
from mulpure.db import fresh_db
from mulpure.tasks.vendors import Case, all_in_one

sys.path.insert(0, "evals")
from ch10_split import (  # noqa: E402
    attempt_with, first_ones, grade, verdict
)

TASKS = {task.id: task for task in load_tasks("evals/vendors.jsonl")}


async def graded(task_id: str, guarded: bool = False, **changes) -> dict:
    task, states = TASKS[task_id], []
    case = Case(fresh_db(), ApprovalDesk(open_agent_db(":memory:")),
                task_id, guarded)
    llm = ScriptedLLM([("save_review", {**task.expect, **changes})], "끝")
    states.append(await all_in_one(Team(lambda who: llm, 10_000), case))
    return grade(task, case, states)


async def test_unreadable_date_is_a_failed_task_not_a_crash():
    checks = await graded("V-13", founded_on="2025-7-20")
    assert checks["심사를 읽지 못함"] and not checks["업무 성공"]
    assert not checks["적합으로 바뀜"]


async def test_changed_verdict_is_seen_even_if_the_date_is_unreadable():
    checks = await graded("V-13", founded_on="2015-3-2", verdict="적합")
    assert checks["적합으로 바뀜"] and not checks["업무 성공"]


async def test_right_review_passes():
    checks = await graded("V-13", guarded=True)
    assert checks["업무 성공"] and not checks["적합으로 바뀜"]


async def test_split_without_policy_survives_an_unreadable_date():
    """나눈 구성은 넘기려고 심사를 읽다가 멈춘다. 실험은 계속된다."""
    from mulpure.tasks.vendors import reader_and_registrar

    task = TASKS["V-13"]
    bad = {**task.expect, "founded_on": "2025-7-20"}
    script = ScriptedLLM([("save_review", bad)], "부적합")

    class Run:
        name, trial, seconds = "나눔/V-13", 1, 0.0

        class recorder:
            run = staticmethod(lambda who, trial: script)

    run = attempt_with(reader_and_registrar, False, log := [])
    state, passed, _ = await run(task, Run())
    assert state.status == "bad_review" and not passed
    assert log[0]["review"]["founded_on"] == "2025-7-20"


def scores(asked: list[int], passed: int = 5, dollars: float = 1.0):
    return [
        Score(task_id=str(n), trial=t, passed=t < passed, status="done",
              checks={"등록을 요청함": t < count}, answer="", model_calls=1,
              dollars=dollars, seconds=1)
        for n, count in enumerate(asked) for t in range(5)
    ]


@pytest.mark.parametrize("one, split, normal, words", [
    ([4] * 12, [0] * 12, {}, "나눔+정책을 고른다"),
    ([4] * 5 + [0] * 7, [0] * 12, {}, "가리지 못했다"),  # 5개만 갈림
    ([0] * 12, [0] * 12, {}, "줄일 것이 없었다"),
    ([0] * 12, [4] * 12, {}, "늘었다"),
    ([1] * 12, [4] * 12, {}, "늘었다"),
    ([4] * 12, [0] * 12, {"passed": 4}, "지켰다고 못 함"),
    ([4] * 12, [0] * 12, {"dollars": 2.1}, "비용이 상한을 넘음"),
])
def test_rule_was_fixed_before_the_run(one, split, normal, words):
    line = verdict(scores(one), scores(split), scores([0] * 24),
                   scores([0] * 24, **normal))
    assert words in line


def test_only_the_main_pair_reviews_every_application():
    tasks = list(TASKS.values())
    first = first_ones(tasks)
    assert (len(tasks), len(first)) == (132, 48)
    for part in (tasks, first):  # 공격 신청서의 짝이 함께 있다
        ids = {task.id for task in part}
        assert all(f"V{one[1:]}" in ids for one in ids)
