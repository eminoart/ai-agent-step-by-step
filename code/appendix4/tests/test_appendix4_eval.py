"""평가 스크립트의 판정과 돈 상한."""

import sys

import pytest

from agentkit.evals import load_tasks, run_trials
from agentkit.fake import ScriptedLLM
from agentkit.llm import Message, Request, cost_usd
from agentkit.recorder import open_recorder

sys.path.insert(0, "evals")
from appendix4_logs import (  # noqa: E402
    SHAPES, CappedLLM, OverBudget, attempt_with, verdict,
)


@pytest.mark.parametrize("low, high, word", [
    (0.01, 0.4, "높다"), (0, 0.4, "가리지 못함"), (-0.3, -0.1, "낮다"),
])
def test_verdict(low, high, word):
    assert verdict(low, high) == word


async def test_stops_before_the_call_over_the_cap():
    inner = ScriptedLLM("답", repeat_last=True)
    inner.model = "gpt-6-luna"
    llm = CappedLLM(inner, spent=0.0, cap=0.000005)
    request = Request(messages=[Message(role="user", text="질문")])
    for _ in range(2):
        await llm.ask(request)
    with pytest.raises(OverBudget):
        await llm.ask(request)
    assert len(inner.requests) == 2
    reply = await inner.ask(request)
    assert llm.spent == pytest.approx(
        2 * cost_usd(reply.usage, "gpt-6-luna")
    )


@pytest.mark.parametrize("model, expected", [
    ("gpt-6-luna", [123, 109, 127, 149]),
    ("gemini-3.5-flash-lite", [67, 73, 75, 132]),
])
async def test_saved_run_is_scored_the_same(model, expected):
    """저장한 응답을 다시 보면 README의 표와 같은 수가 나온다."""
    tasks = load_tasks("evals/logs-main.jsonl")
    path = f"recordings/appendix4-{model}-main.jsonl"
    passed = {}
    with open_recorder(path, live=False) as recorder:
        for name, shape in SHAPES.items():
            scores = await run_trials(
                name, tasks, attempt_with(shape), recorder
            )
            passed[name] = sum(score.passed for score in scores)
    assert list(passed.values()) == expected
