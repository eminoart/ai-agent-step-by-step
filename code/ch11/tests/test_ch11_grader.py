"""회귀 평가의 채점과 판정. 모델 없이 확인한다."""

import sys

import pytest

sys.path.insert(0, "evals")
import ch11_change  # noqa: E402
from ch11_change import MARGIN, attempt_with, only, verdict  # noqa: E402

from agentkit import recorder  # noqa: E402
from agentkit.evals import Score, load_tasks  # noqa: E402
from agentkit.fake import ScriptedLLM  # noqa: E402
from mulpure.tasks.night import SYSTEM  # noqa: E402

TASKS = load_tasks("evals/night.jsonl")


def scores(missed=(), woken=(), trials=3) -> list[Score]:
    return [
        Score(
            task_id=task.id, trial=trial, passed=True, status="done",
            answer="", model_calls=1, dollars=0, seconds=0,
            checks={"놓침": task.id in missed, "불필요": task.id in woken},
        )
        for task in TASKS for trial in range(trials)
    ]


def ids(urgent: bool) -> list[str]:
    return [t.id for t in TASKS if t.expect["urgent"] is urgent]


def test_missing_more_urgent_reports_rejects_the_change():
    bad = scores(missed=ids(True)[:10])
    assert "더 놓친다" in verdict(scores(), bad, TASKS)


def test_one_missed_task_is_enough_to_stay():
    text = verdict(scores(), scores(missed=ids(True)[:1]), TASKS)
    assert "가리지 못했다" in text and MARGIN == 0.03


def test_passing_words_do_not_promise_a_margin():
    """놓침이 0번이어도 긴급 48개로는 3% 안이라고 말할 수 없다."""
    text = verdict(scores(), scores(), TASKS)
    assert "이 48개에서는 늘었다는 증거가 없다" in text
    assert "넘게 늘지 않았다" not in text


def test_fewer_needless_calls_count_only_after_the_first_check():
    base = scores(woken=ids(False)[:12])
    assert "바꿀 만하다" in verdict(base, scores(), TASKS)
    assert "더 놓친다" in verdict(
        base, scores(missed=ids(True)[:10]), TASKS
    )


def test_better_average_can_still_miss_more():
    """평균은 올랐는데 긴급을 더 놓치는 경우."""
    base = scores(woken=ids(False)[:20])
    other = scores(missed=ids(True)[:8])
    wrong = [
        sum(s.checks["놓침"] or s.checks["불필요"] for s in group)
        for group in (base, other)
    ]
    assert wrong[0] > wrong[1]
    assert "바꾸지 않는다" in verdict(base, other, TASKS)


async def grade_run(task_id: str, *turns):
    task = next(task for task in TASKS if task.id == task_id)
    llm = ScriptedLLM(*turns)
    llm.model, llm.trial = "gemini-3.5-flash-lite", 1
    return await attempt_with(SYSTEM, [])(task, llm)


async def test_words_are_not_counted_as_a_call():
    label = ("label_report", {
        "service": "결제", "severity": "보통", "sure": True,
    })
    _, right, checks = await grade_run(
        "C-01", [("read_report", {})], [label], "당직자를 불렀습니다"
    )
    assert not right and checks["놓침"] and checks["모델이 안 부름"]


async def test_empty_reply_is_scored_not_raised():
    state, right, checks = await grade_run("C-01", "")
    assert state.status == "empty_reply" and not right
    assert checks["코드가 부름"] and not checks["놓침"]


def test_only_splits_by_urgency():
    assert len(only(scores(), TASKS, True)) == 48 * 3


async def test_finished_company_is_not_asked_again(
    tmp_path, monkeypatch, capsys
):
    """뒤 회사에서 끊겨도 앞 회사의 응답은 다시 받지 않는다."""
    few = [t for t in TASKS if t.expect["urgent"]][:2]
    few += [t for t in TASKS if not t.expect["urgent"]][:2]
    asked = {"gemini-3.5-flash-lite": 0, "gpt-6-luna": 0}

    class Company:
        cut = True

        def __init__(self, model):
            self.model = model

        async def ask(self, request):
            if Company.cut and asked["gpt-6-luna"] == 2:
                raise TimeoutError
            asked[self.model] += 1
            return await ScriptedLLM("끝").ask(request)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ch11_change, "load_tasks", lambda _: few)
    monkeypatch.setattr(recorder, "new_llm", Company)
    monkeypatch.setattr(
        sys, "argv", ["ch11_change", "--live", "--trials", "1"]
    )
    with pytest.raises(TimeoutError):
        await ch11_change.main()
    assert asked == {"gemini-3.5-flash-lite": 8, "gpt-6-luna": 2}
    Company.cut = False
    await ch11_change.main()
    assert asked == {"gemini-3.5-flash-lite": 8, "gpt-6-luna": 4}
    printed = capsys.readouterr().out
    assert "받아 둔 응답" in printed
    assert "어느 쪽이 덜 놓치는지는 가리지 못했다" in printed
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--again"])
    await ch11_change.main()
    assert asked == {"gemini-3.5-flash-lite": 16, "gpt-6-luna": 8}
