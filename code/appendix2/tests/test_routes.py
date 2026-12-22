"""나눠 쓰기: 회사 안에서만 쓸 자료가 밖의 모델로 넘어가지 않는다."""

import pytest
from openai import APIConnectionError

from agentkit import recorder, routes
from agentkit.llm import LocalLLM, Message, Request
from agentkit.routes import NoModel, Route, choose, open_llm
from mulpure.model_routes import ROUTES

LOCAL, CHEAP = "qwen3.5:4b", "gpt-6-luna"
DEAD = "http://127.0.0.1:9/v1"  # 아무도 듣지 않는 곳


def test_first_passed_and_alive_model_is_used():
    route = Route(inside_only=False, passed=(LOCAL, CHEAP))
    assert choose(route, {LOCAL, CHEAP}) == LOCAL
    assert choose(route, {CHEAP}) == CHEAP


@pytest.mark.parametrize("passed, alive", [
    ((LOCAL, CHEAP), {CHEAP}),  # 사내 모델이 꺼짐
    ((CHEAP,), {LOCAL, CHEAP}),  # 싼 모델만 통과
    (("이름만 사내 모델",), {"이름만 사내 모델"}),  # 확인하지 않은 모델
    ((), {LOCAL, CHEAP}),
])
def test_inside_only_job_never_gets_outside_model(passed, alive):
    with pytest.raises(NoModel):
        choose(Route(inside_only=True, passed=passed), alive)


@pytest.fixture
def no_outside(monkeypatch):
    """밖의 모델을 만들기만 해도 실패하게 한다."""

    def fail(*args):
        raise AssertionError("밖의 모델을 부르려 함")

    monkeypatch.setattr(recorder, "GeminiLLM", fail)
    monkeypatch.setattr(recorder, "OpenAILLM", fail)


async def test_dead_local_server_stops_the_job(no_outside):
    route = Route(inside_only=True, passed=(LOCAL, CHEAP))
    with pytest.raises(NoModel, match="사람에게"):
        await open_llm(route, DEAD)


async def test_dead_local_server_is_replaced_when_allowed(monkeypatch):
    monkeypatch.setattr(routes, "new_llm", lambda name: name)
    route = Route(inside_only=False, passed=(LOCAL, CHEAP))
    assert await open_llm(route, DEAD) == CHEAP


async def test_server_dying_midway_does_not_switch(no_outside):
    """실행 도중에 꺼지면 오류로 멈춘다. 다른 모델로 이어 가지 않는다."""
    with pytest.raises(APIConnectionError):
        await LocalLLM(LOCAL, DEAD).ask(
            Request(messages=[Message(role="user", text="고객 이력")])
        )


def test_table_uses_only_models_that_run():
    for route in ROUTES.values():
        for name in route.passed:
            assert name in routes.INSIDE or name in (
                "gemini-3.5-flash-lite", CHEAP
            )
