"""평가 도구: 반복, 구간, 비교를 모델 없이 확인한다."""

from agentkit.evals import (
    Score, Task, by_task, cautions, difference, grid, interval,
    load_tasks, rate, run_trials, save_scores,
)
from agentkit.fake import ScriptedLLM
from agentkit.loop import run_agent
from agentkit.recorder import Recorder
from agentkit.state import RunState


def score(task: str, trial: int, passed: bool) -> Score:
    return Score(
        task_id=task, trial=trial, passed=passed, checks={"경로": False},
        status="done", answer="", model_calls=1, dollars=0, seconds=1,
    )


def scores(marks: dict[str, str]) -> list[Score]:
    return [
        score(task, trial, mark == "O")
        for task, row in marks.items()
        for trial, mark in enumerate(row, 1)
    ]


def test_rate_and_grid():
    results = scores({"a": "OO", "b": "Ox"})
    assert by_task(results) == {"a": 1.0, "b": 0.5}
    middle, low, high = rate(results)
    assert (middle, low, high) == (0.75, 0.5, 1.0)
    assert rate(results, "경로")[0] == 0
    assert grid(results) == "  a OO\n  b Ox"


def test_repeating_same_task_does_not_shrink_interval():
    """과제가 그대로면 반복을 늘려도 구간은 좁아지지 않는다."""
    few = scores({"a": "O", "b": "x", "c": "O"})
    many = scores({"a": "O" * 50, "b": "x" * 50, "c": "O" * 50})
    assert rate(few) == rate(many)


def test_interval_is_reproducible():
    values = [1, 0, 1, 1, 0.4]
    assert interval(values) == interval(values)


def test_difference_pairs_same_tasks():
    base = scores({"a": "xx", "b": "OO"})
    other = scores({"b": "OO", "a": "OO"})
    assert difference(base, other)[0] == 0.5


def test_caution_when_few_tasks_fail():
    few = scores({"a": "Ox", "b": "OO"})
    many = scores({name: "Ox" for name in "abcde"})
    text = cautions({"적음": few, "많음": many})
    assert "적음, 실패한 과제가 1개" in text and "많음" not in text


async def test_each_trial_calls_model_again(tmp_path):
    llm = ScriptedLLM("끝", repeat_last=True)
    llm.model = "gemini-3.5-flash-lite"  # 비용 계산용

    async def attempt(task, run):
        state = RunState.start("", task.question)
        state = await run_agent(state, run, [])
        return state, state.answer == "끝", {}

    tasks = [Task(id="a", question="?"), Task(id="b", question="?")]
    with Recorder(tmp_path / "r.jsonl", llm, llm.model) as recorder:
        results = await run_trials("구성", tasks, attempt, recorder, 3)
    assert len(results) == len(llm.requests) == 6
    saved = tmp_path / "없던 폴더" / "s.jsonl"
    save_scores(saved, {"구성": results})
    lines = saved.read_text(encoding="utf-8")
    assert len(lines.splitlines()) == 6


def test_task_keeps_extra_fields():
    tasks = load_tasks("evals/rules.jsonl")
    assert len({task.id for task in tasks}) == 30
    assert tasks[0].employee_id == "E101"
