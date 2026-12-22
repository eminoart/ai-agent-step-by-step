"""업무마다 쓸 모델을 고른다. 쓸 모델이 없으면 멈추고 사람에게 넘긴다."""

from collections.abc import Collection
from dataclasses import dataclass

import httpx2

from agentkit.llm import LLM, LOCAL_URL, LocalLLM, inside_http
from agentkit.recorder import new_llm

# 회사 안에서 도는 모델. 주소와 실행 방식을 사람이 확인한 것만 적음
INSIDE = {"qwen3.5:4b", "gemma4:e4b"}


@dataclass(frozen=True)
class Route:
    inside_only: bool  # 자료를 회사 밖으로 보내지 않기로 한 업무
    passed: tuple[str, ...]  # 이 업무로 재서 통과한 모델. 먼저 쓸 것부터


class NoModel(RuntimeError):
    """이 업무에 쓸 수 있는 모델이 없음."""


def choose(route: Route, alive: Collection[str]) -> str:
    """통과했고, 자료를 보내도 되고, 지금 켜져 있는 첫 모델."""
    for name in route.passed:
        if route.inside_only and name not in INSIDE:
            continue
        if name in alive:
            return name
    raise NoModel("쓸 수 있는 모델이 없음. 사람에게 넘기기")


async def alive_models(
    route: Route, url: str = LOCAL_URL
) -> set[str]:
    """켜진 모델. 밖의 모델은 켜져 있다고 보고, 안의 모델만 물어본다."""
    outside = set(route.passed) - INSIDE
    server = url.rstrip("/").removesuffix("/v1")
    try:
        async with inside_http(timeout=5) as http:
            answer = await http.get(f"{server}/api/tags")  # Ollama만
            answer.raise_for_status()
            names = {
                model["name"] for model in answer.json()["models"]
                if not model.get("remote_host")  # 별명이어도 밖이면 뺌
            }
    except (
        httpx2.HTTPError, ValueError, KeyError, TypeError, AttributeError
    ):
        names = set()  # 꺼져 있거나 Ollama의 답이 아님
    return outside | (names & INSIDE)


async def open_llm(route: Route, url: str = LOCAL_URL) -> LLM:
    """실행 하나를 시작할 때 한 번 고른다. 도중에 바꾸지 않는다."""
    name = choose(route, await alive_models(route, url))
    if name in INSIDE:  # 살아 있는지 물어본 그 주소로 부름
        return LocalLLM(name, url)
    return new_llm(name)
