"""공급자 인터페이스: 원래 응답 보관과 되돌려 주기."""

from types import SimpleNamespace

import pytest

from agentkit.llm import (
    CreditCheck, GeminiLLM, Message, NoCredit, Request, ToolSpec, Usage,
    cost_usd, from_gemini, gemini_options, to_gemini,
)


class Step(SimpleNamespace):
    def model_dump(self, **_):
        return dict(vars(self))


THOUGHT = {"type": "thought", "signature": "서명"}
CALL = {
    "type": "function_call", "id": "c1", "name": "find",
    "arguments": {"query": "도마"},
}


def gemini_reply() -> Message:
    steps = [Step(**THOUGHT), Step(**CALL)]
    return from_gemini(SimpleNamespace(steps=steps, output_text=None))


def test_tool_call_is_read_from_provider_reply():
    call = gemini_reply().calls[0]
    assert (call.id, call.name, call.args) == (
        "c1", "find", {"query": "도마"}
    )


def test_raw_reply_goes_back_unchanged_after_save_and_load():
    saved = gemini_reply().model_dump_json()
    loaded = Message.model_validate_json(saved)
    assert to_gemini([loaded]) == [THOUGHT, CALL]


def test_tool_result_keeps_call_id_and_error():
    message = Message(
        role="tool", call_id="c1", name="find", text="없음", is_error=True
    )
    step = to_gemini([message])[0]
    assert step["call_id"] == "c1"
    assert step["is_error"] is True


def test_reply_from_other_provider_is_sent_as_text():
    message = Message(
        role="model", text="안녕", provider="other", raw=[{"x": 1}]
    )
    assert to_gemini([message])[0]["type"] == "model_output"


def test_options_only_include_what_was_asked():
    assert gemini_options(Request(messages=[])) == {}
    spec = ToolSpec(name="find", description="찾기", parameters={})
    options = gemini_options(Request(messages=[], tools=[spec]))
    assert options["tools"][0]["type"] == "function"
    assert "output_schema" not in options


def test_cost_counts_cached_input_once():
    usage = Usage(input=1_000_000, cached=1_000_000)
    assert cost_usd(usage, "gemini-3.5-flash-lite") == 0.03


def test_model_without_price_stops_before_any_call(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "없는 키".encode().hex())
    with pytest.raises(ValueError, match="PRICES"):
        GeminiLLM("gemini-no-price")


@pytest.mark.parametrize("code, expected", [
    (402, NoCredit), (500, ConnectionError),
])
def test_only_missing_credit_is_explained(code, expected):
    error = ConnectionError("영어 메시지")
    error.status_code = code
    with pytest.raises(expected):
        with CreditCheck():
            raise error


@pytest.mark.parametrize("status, finished", [
    ("completed", True), ("requires_action", True),
    ("incomplete", False), ("failed", False),
])
async def test_cut_reply_is_marked(status, finished, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "없는 키".encode().hex())
    usage = SimpleNamespace(
        total_input_tokens=1, total_cached_tokens=0,
        total_output_tokens=1, total_thought_tokens=0,
    )
    response = SimpleNamespace(
        status=status, steps=[], output_text="중간에 끊", usage=usage
    )

    async def create(**_):
        return response

    llm = GeminiLLM()
    interactions = SimpleNamespace(create=create)
    llm._client = SimpleNamespace(
        aio=SimpleNamespace(interactions=interactions)
    )
    assert (await llm.ask(Request(messages=[]))).finished is finished
