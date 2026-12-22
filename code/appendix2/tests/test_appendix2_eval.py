"""부록 2의 채점과 판정. 모델은 부르지 않는다."""

import sys

import pytest

from agentkit.llm import Message, ToolCall
from agentkit.state import RunState
from agentkit.tools import failed

sys.path.insert(0, "evals")
from appendix2_models import CONFIGS, broken_calls, verdict  # noqa: E402


def finished(name: str, args: dict, text: str) -> RunState:
    call = ToolCall(id="c1", name=name, args=args)
    state = RunState.start("", "?")
    state.messages.append(Message(role="model", calls=[call]))
    state.finish_call(call, failed(text))
    state.messages.append(Message(role="model", text="결론: 3일"))
    return state


@pytest.mark.parametrize("text, count", [
    ("없는 도구: find. 있는 도구: search_rules", 1),
    ("인자가 맞지 않음. query: Field required", 1),
    ("없는 규정: HR-99. search_rules로 찾기", 0),
])
def test_only_broken_shape_is_counted(text, count):
    assert broken_calls(finished("read_rule", {}, text)) == count


def test_call_written_as_text_is_counted():
    state = finished("read_rule", {}, "없는 규정: HR-99.")
    state.messages[-1].text = '<tool_call>{"name": "read_rule"}</tool_call>'
    assert broken_calls(state) == 1


@pytest.mark.parametrize("low, high, words", [
    (-0.05, 0.02, "바꿔도 된다"), (-0.17, 0.01, "가리지 못함"),
    (-0.77, -0.44, "낮음"), (-0.04, -0.01, "바꿔도 된다"),
])
def test_verdict_follows_the_rule_set_before(low, high, words):
    assert words in verdict(low, high)


def test_every_config_has_its_own_recording():
    paths = {config.path for config in CONFIGS}
    assert len(paths) == len(CONFIGS)
    assert all(path.exists() and ":" not in path.name for path in paths)
