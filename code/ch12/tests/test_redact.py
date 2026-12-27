"""가림 처리: 찾는 것과 놓치는 것."""

import pytest

from agentkit.fake import ScriptedLLM
from agentkit.loop import make_dispatch, run_agent
from agentkit.redact import redact, with_redaction
from agentkit.state import RunState
from agentkit.tools import tool


@pytest.mark.parametrize("text, expected", [
    ("000-0000-2002로 전화", "[전화번호 가림]로 전화"),
    ("00000002002", "[전화번호 가림]"),
    ("000)000-2002로 전화", "[전화번호 가림]로 전화"),
    ("000 - 0000 - 2002", "[전화번호 가림]"),
    ("+82-00-0000-2002로", "[전화번호 가림]로"),
    ("+82 (0)00 0000 2002", "[전화번호 가림]"),
    ("82 00 0000 2002", "[전화번호 가림]"),
    ("000\u20130000\u20142002", "[전화번호 가림]"),
    ("000/0000/2002", "[전화번호 가림]"),
    ("0 0 0 0 0 0 0 2 0 0 2로", "[전화번호 가림]로"),
    ("전화-000-0000-2002", "전화-[전화번호 가림]"),
    ("가상시 가람구 들꽃동 12-3", "[주소 가림]"),
    ("bora@example.com으로 보냄", "[메일 주소 가림]으로 보냄"),
    ("가상시 가람구 새벽로 9, 505호로", "[주소 가림]로"),
])
def test_known_shapes_are_masked(text, expected):
    assert redact(text) == expected


@pytest.mark.parametrize("text", [
    "MO-26001", "MT-7001", "2026-12-14", "MP-1003", "58000원",
    "승인 1543-0749", "1500-2000원", "82,000원", "82000001101",
    "2026/12/14", "12/14/2026", "82 100 2000", "0 1 2 3 4 5",
    "20261214001", "오늘 2시 택배로 3개 보냈어요", "다시 택배로 3개",
])
def test_business_numbers_survive(text):
    assert redact(text) == text


@pytest.mark.parametrize("text", [
    "문가을 님이 대신 받음",
    "공공공 공공공공 이공공칠",
    "들꽃로 사십사번지",
    "0000-0000",  # 지역 번호가 없는 번호
    "1500-0000",  # 대표번호. 카드 승인 번호와 모양이 같아 가리지 않음
    "000_0000_2002",  # 밑줄
    "000 00 00 2002",  # 다르게 끊은 번호
    "000000-0000000",  # 주민등록번호 모양
    "000-000-000000",  # 계좌번호 모양
    "들꽃동 12-3",  # 시군구 없이 쓴 지번
])
def test_known_misses(text):
    """놓치는 값. 바뀌면 README의 한계 설명도 고친다."""
    assert redact(text) == text


def test_known_false_alarm():
    """잘못 가리는 글. 모양이 주소와 같으면 구별하지 못한다."""
    assert redact("다시 퀵으로 2번 보냄") == "[주소 가림]번 보냄"


async def test_state_never_holds_original():
    @tool(effect="read")
    def memo() -> str:
        """메모."""
        return "000-0000-2002로 전화"

    llm = ScriptedLLM([("memo", {})], "끝")
    dispatch = with_redaction(make_dispatch([memo]))
    state = await run_agent(
        RunState.start("", "질문"), llm, [memo], dispatch
    )
    assert "2002" not in state.model_dump_json()
    assert "2002" not in llm.requests[1].model_dump_json()
