"""팀 예산과 모아 하기. 모델 없이 확인한다."""

import pytest

from agentkit.fake import ScriptedLLM
from agentkit.loop import Limits
from agentkit.state import RunState
from agentkit.team import Job, Team
from agentkit.tools import tool


@tool(effect="read")
def look() -> str:
    """본다."""
    return "봤음"


def job(name="작업자"):
    return Job(name, RunState.start("", "해 줘"), [look])


async def test_everyone_spends_the_same_budget():
    # 가짜 모델은 한 번에 15토큰을 쓴다
    team = Team(lambda who: ScriptedLLM([("look", {})], "끝"), 1000)
    states = await team.run_together([job(), job(), job()])
    assert [state.status for state in states] == ["done"] * 3
    assert team.tokens == 3 * 2 * 15
    assert team.model_calls == 6


async def test_budget_stops_before_the_next_call():
    team = Team(lambda who: ScriptedLLM([("look", {})], "끝"), 15)
    state = await team.run(job())
    assert state.status == "team_budget"
    assert len(state.finished_calls()) == 1  # 요청한 도구까지는 실행
    late = await team.run(job())
    assert (late.status, late.model_calls) == ("team_budget", 0)


async def test_names_are_never_reused():
    seen = []

    def hire(who):
        seen.append(who)
        return ScriptedLLM("끝")

    team = Team(hire, 1000)
    await team.run_together([job(), job()])
    await team.run(job("조율"))
    assert seen == ["작업자-1", "작업자-2", "조율-3"]


async def test_other_errors_are_not_hidden():
    @tool(effect="read")
    def broken() -> str:
        """고장."""
        raise RuntimeError("버그")

    team = Team(lambda who: ScriptedLLM([("broken", {})]), 1000, Limits())
    with pytest.raises(RuntimeError):
        await team.run(Job("작업자", RunState.start("", "?"), [broken]))
