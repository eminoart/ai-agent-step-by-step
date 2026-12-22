"""루프: 순서, 멈춤 조건, 저장했다 이어 하기."""

import pytest

from agentkit.fake import ScriptedLLM
from agentkit.loop import Limits, StopRun, make_dispatch, run_agent
from agentkit.state import RunState
from agentkit.tools import tool

done: list[str] = []


@tool(effect="read")
def look(name: str) -> str:
    """이름을 본다."""
    done.append(name)
    return f"{name} 있음"


@pytest.fixture(autouse=True)
def clear():
    done.clear()


def start() -> RunState:
    return RunState.start("지시문", "질문")


async def test_runs_tools_then_answers():
    llm = ScriptedLLM(
        [("look", {"name": "가"}), ("look", {"name": "나"})], "끝"
    )
    state = await run_agent(start(), llm, [look])
    assert (state.status, state.answer) == ("done", "끝")
    assert done == ["가", "나"]
    roles = [m.role for m in llm.requests[1].messages]
    assert roles == ["user", "model", "tool", "tool"]
    assert state.usage.input == 20


async def test_unknown_tool_is_told_to_model():
    llm = ScriptedLLM([("delete_all", {})], "끝")
    state = await run_agent(start(), llm, [look])
    _, result = state.finished_calls()[0]
    assert result.is_error and "look" in result.text


async def test_stops_on_model_call_limit():
    llm = ScriptedLLM(*[[("look", {"name": str(i)})] for i in range(9)])
    limits = Limits(max_model_calls=3)
    state = await run_agent(start(), llm, [look], limits=limits)
    assert state.status == "max_model_calls"
    assert len(llm.requests) == 3
    assert state.answer == ""


async def test_stops_on_repeated_call():
    llm = ScriptedLLM([("look", {"name": "가"})], repeat_last=True)
    state = await run_agent(start(), llm, [look])
    assert state.status == "repeated_call"
    assert done == ["가", "가"]


async def test_empty_reply_is_not_success():
    state = await run_agent(start(), ScriptedLLM(""), [look])
    assert state.status == "empty_reply"


@pytest.mark.parametrize("turn", ["수요일에 도", [("look", {"name": "가"})]])
async def test_cut_reply_is_not_done(turn):
    llm = ScriptedLLM(turn)
    whole = llm.ask

    async def cut(request):
        reply = await whole(request)
        return reply.model_copy(update={"finished": False})

    llm.ask = cut
    state = await run_agent(start(), llm, [look])
    assert (state.status, state.answer) == ("incomplete_reply", "")
    assert done == []  # 끊긴 요청은 실행하지 않음


async def test_same_tool_name_is_refused():
    with pytest.raises(ValueError, match="look"):
        make_dispatch([look, look])


async def test_wrapped_dispatch_can_pause_and_resume_from_file():
    """뒤 장의 장치가 쓰는 길: 멈춤, 저장, 읽기, 이어 하기."""
    inner = make_dispatch([look])

    async def ask_first(call, state):
        if call.args["name"] == "나":
            raise StopRun("needs_approval", call.id)
        return await inner(call, state)

    llm = ScriptedLLM(
        [("look", {"name": "가"}), ("look", {"name": "나"})], "끝"
    )
    state = await run_agent(start(), llm, [look], ask_first)
    assert state.status == "needs_approval"
    assert [c.args["name"] for c in state.pending] == ["나"]

    loaded = RunState.model_validate_json(state.model_dump_json())
    assert loaded == state
    state = await run_agent(loaded, llm, [look], inner)
    assert state.answer == "끝"
    assert done == ["가", "나"]  # 끝난 도구는 다시 실행하지 않음


async def test_watch_sees_every_step():
    seen = []
    llm = ScriptedLLM([("look", {"name": "가"})], "끝")
    await run_agent(
        start(), llm, [look],
        watch=lambda s: seen.append((len(s.messages), len(s.pending))),
    )
    assert seen == [(2, 1), (3, 0), (4, 0)]
