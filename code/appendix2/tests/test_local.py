"""내 컴퓨터의 모델: 바뀌는 것은 주소, 이름, 생각 설정뿐."""

from types import SimpleNamespace

import httpx2
import pytest
from openai import InternalServerError

from agentkit.llm import LocalLLM, Message, Request, cost_usd
from agentkit.loop import run_agent
from agentkit.recorder import new_llm
from agentkit.state import RunState


def with_create(llm, create):
    llm._client = SimpleNamespace(responses=SimpleNamespace(create=create))
    return llm


@pytest.mark.parametrize("think, sent_effort", [
    (False, {"effort": "none"}), (True, None),
])
async def test_request_is_the_same_but_thinking(think, sent_effort):
    sent = {}

    async def create(**options):
        sent.update(options)
        return SimpleNamespace(
            status="completed", output=[], output_text="답", usage=None
        )

    llm = with_create(LocalLLM("qwen3.5:4b", think=think), create)
    await llm.ask(Request(messages=[Message(role="user", text="안녕")]))
    assert sent.get("reasoning") == sent_effort
    assert sent["store"] is False


async def test_unreadable_tool_call_ends_as_result():
    """서버가 도구 요청을 읽지 못해 500을 내도 실험이 멈추지 않는다."""

    async def create(**_):
        raise InternalServerError(
            "도구 요청을 읽지 못함", body=None, response=httpx2.Response(
                500, request=httpx2.Request("POST", "http://127.0.0.1/")
            ),
        )

    llm = with_create(LocalLLM("qwen3.5:4b"), create)
    state = await run_agent(RunState.start("", "?"), llm, [])
    assert state.status == "incomplete_reply" and state.answer == ""
    assert state.messages[-1].raw[0]["type"] == "server_error"
    assert cost_usd(state.usage, "qwen3.5:4b") == 0


def test_local_name_chooses_local(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL", "gemma4:e4b")
    assert new_llm().provider == "local"
