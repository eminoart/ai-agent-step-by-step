"""OpenAI로 바꿔도 agentkit의 다른 코드는 그대로 쓴다."""

import json
from types import SimpleNamespace

import pytest

from agentkit.llm import (
    CreditCheck, Message, NoCredit, OpenAILLM, Request, ToolSpec,
    from_openai, openai_options, read_args, to_openai,
)
from agentkit.recorder import new_llm


class Item(SimpleNamespace):
    def model_dump(self, **_):
        return dict(vars(self))


THOUGHT = {"type": "reasoning", "id": "rs1", "encrypted_content": "암호"}
CALL = {
    "type": "function_call", "id": "fc1", "call_id": "c1",
    "name": "find", "arguments": '{"query": "도마"}',
}


def openai_reply() -> Message:
    items = [Item(**THOUGHT), Item(**CALL)]
    return from_openai(SimpleNamespace(output=items, output_text=""))


def test_tool_call_uses_call_id_and_parsed_args():
    call = openai_reply().calls[0]
    assert (call.id, call.name, call.args) == (
        "c1", "find", {"query": "도마"}
    )


def test_raw_items_go_back_unchanged_after_save_and_load():
    loaded = Message.model_validate_json(openai_reply().model_dump_json())
    assert to_openai([loaded]) == [THOUGHT, CALL]


def test_tool_error_is_written_in_the_output():
    message = Message(
        role="tool", call_id="c1", name="find", text="없음", is_error=True
    )
    assert to_openai([message]) == [{
        "type": "function_call_output", "call_id": "c1",
        "output": "[오류] 없음",
    }]


@pytest.mark.parametrize("text", ['{"query": "도', "[1]", '"글"'])
def test_broken_args_do_not_stop_the_run(text):
    assert read_args(text) == {"읽지 못한 인자": text}
    assert read_args("") == {}


def test_options_carry_instructions_and_schema():
    spec = ToolSpec(name="find", description="찾기", parameters={})
    options = openai_options(Request(
        system="지시", messages=[], tools=[spec],
        output_schema={"type": "object"},
    ))
    assert options["instructions"] == "지시"
    assert options["tools"][0]["strict"] is False
    assert options["text"]["format"]["schema"] == {"type": "object"}


@pytest.mark.parametrize("status, finished", [
    ("completed", True), ("incomplete", False), ("failed", False),
])
async def test_nothing_is_stored_and_cut_reply_is_marked(
    status, finished, monkeypatch
):
    monkeypatch.setenv("OPENAI_API_KEY", "없는 키".encode().hex())
    sent = {}

    async def create(**options):
        sent.update(options)
        return SimpleNamespace(
            status=status, output=[], output_text="중간", usage=None
        )

    llm = OpenAILLM("gpt-6-luna")
    llm._client = SimpleNamespace(responses=SimpleNamespace(create=create))
    reply = await llm.ask(Request(
        messages=[Message(role="user", text="안녕")]
    ))
    assert reply.finished is finished
    assert sent["store"] is False
    assert sent["prompt_cache_options"] == {"mode": "explicit"}
    assert json.dumps(sent, ensure_ascii=False)


def test_model_name_chooses_the_company(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "없는 키".encode().hex())
    monkeypatch.setenv("GEMINI_API_KEY", "없는 키".encode().hex())
    monkeypatch.delenv("AGENT_MODEL", raising=False)
    assert new_llm("gpt-6-luna").provider == "openai"
    assert new_llm().provider == "gemini"
    monkeypatch.setenv("AGENT_MODEL", "gpt-6-luna")
    assert new_llm().provider == "openai"
    with pytest.raises(ValueError, match="PRICES"):
        new_llm("gpt-no-price")


def test_used_up_quota_is_explained():
    error = ConnectionError("영어 메시지")
    error.code = "insufficient_quota"
    with pytest.raises(NoCredit, match="OpenAI"):
        with CreditCheck():
            raise error
