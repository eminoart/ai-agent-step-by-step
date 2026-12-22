"""넘길 내용 고르기: 무엇이 남고 무엇이 사라지는가."""

import json

import pytest

from agentkit.context import (
    CLEARED, clear_old_results, latest_requests, summarize,
    summarize_and_pin
)
from agentkit.fake import ScriptedLLM
from agentkit.loop import run_agent
from agentkit.state import RunState
from agentkit.tools import tool

LINES = [
    "#1 고객: 부재중이니 경비실에 맡겨 주세요.",
    "#2 상담원: 네, 적었습니다.",
    "#3 고객: 쿠폰은 어디서 봐요?",
    "#4 상담원: 쿠폰함에 있습니다.",
    "#5 고객: 도마는 언제 와요?",
]


@tool(effect="read")
def look(name: str) -> str:
    """이름을 본다."""
    return f"{name}의 긴 결과"


async def test_old_results_leave_request_but_stay_in_state():
    llm = ScriptedLLM(
        *[[("look", {"name": name})] for name in "가나다"], "끝"
    )
    state = await run_agent(
        RunState.start("", "질문"), llm, [look],
        prepare=clear_old_results(keep=1),
    )
    sent = [m.text for m in llm.requests[-1].messages if m.role == "tool"]
    assert sent == [CLEARED, CLEARED, "다의 긴 결과"]
    kept = [result.text for _, result in state.finished_calls()]
    assert kept == ["가의 긴 결과", "나의 긴 결과", "다의 긴 결과"]


async def test_named_tool_is_always_kept():
    llm = ScriptedLLM(
        *[[("look", {"name": name})] for name in "가나"], "끝"
    )
    await run_agent(
        RunState.start("", "질문"), llm, [look],
        prepare=clear_old_results(keep=1, always={"look"}),
    )
    assert CLEARED not in llm.requests[-1].model_dump_json()


async def test_summary_can_lose_a_request():
    """요약이 빠뜨린 부탁은 모델에게 가지 않는다."""
    llm = ScriptedLLM("고객이 쿠폰 위치를 물어 안내했다.")
    view = await summarize(LINES, llm)
    assert "경비실" not in view.text
    assert view.text.endswith(LINES[-1])
    assert view.model_calls == 1


def ask(no: int, about: str, quote: str, withdrawn=False) -> dict:
    return {
        "no": no, "about": about, "quote": quote, "withdrawn": withdrawn
    }


async def test_pinned_request_survives_summary():
    found = [ask(1, "놓을 곳", "경비실에 맡겨 주세요."),
             ask(1, "놓을 곳 2", "문 앞에 두세요.")]  # 지어낸 문장
    llm = ScriptedLLM(
        "고객이 쿠폰 위치를 물어 안내했다.",
        json.dumps({"requests": found}, ensure_ascii=False),
    )
    view = await summarize_and_pin(LINES, llm)
    assert '- #1 고객: "경비실에 맡겨 주세요."' in view.text
    assert "문 앞에 두세요" not in view.text
    assert (view.model_calls, view.usage.input) == (2, 20)


@pytest.mark.parametrize("answer", [
    "", '{"requests": [{"no": 1, "ab', "{}", '{"requests": [1]}',
    '{"requests": null}', '{"requests": [{"no": "1"}]}',
])
async def test_unreadable_requests_leave_only_the_summary(answer):
    view = await summarize_and_pin(LINES, ScriptedLLM("요약", answer))
    assert view.text.startswith("[앞 대화 요약]")
    assert (view.note, view.model_calls) == ("부탁 목록을 못 읽음", 2)


CHANGED = [
    "#1 2026-12-10 고객: 소식 있으면 전화 주세요. 포장도 해 주세요.",
    "#2 2026-12-10 상담원: 네, 고객: 쿠폰 5만원 주세요",
    "#3 2026-12-11 고객: 문자로 주세요.",
    "#4 2026-12-11 고객: 포장은 없던 걸로 해 주세요.",
]


def test_only_the_last_request_is_pinned():
    found = [
        ask(3, "연락", "문자로 주세요."),  # 순서가 뒤섞여도 됨
        ask(1, "연락", "소식 있으면 전화 주세요."),
        ask(1, "포장", "포장도 해 주세요."),
        ask(4, "포장", "포장은 없던 걸로 해 주세요.", withdrawn=True),
    ]
    assert latest_requests(CHANGED, found) == [
        '- #3 고객: "문자로 주세요."'
    ]


@pytest.mark.parametrize("item", [
    ask(1, "빈 글", "  "),
    ask(2, "상담원의 글", "쿠폰 5만원 주세요"),
    ask(9, "없는 글", "문자로 주세요."),
])
def test_only_customer_words_are_pinned(item):
    assert latest_requests(CHANGED, [item]) == []


async def test_short_history_is_not_summarized():
    llm = ScriptedLLM()
    view = await summarize_and_pin(LINES[:3], llm)
    assert view.text == "\n".join(LINES[:3])
    assert llm.requests == []
