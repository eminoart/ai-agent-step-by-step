"""사내 모델에 보낸 글이 다른 곳으로 가지 않는다. 가짜 서버로 확인한다."""

import asyncio
import json
from contextlib import asynccontextmanager, suppress

import pytest

from agentkit import recorder, routes
from agentkit.llm import PRICES, LocalLLM, Message, Request
from agentkit.routes import NoModel, Route, alive_models, open_llm

LOCAL = "qwen3.5:4b"
DEAD = "http://127.0.0.1:9/v1"  # 아무도 듣지 않는 곳
SECRET = Request(messages=[Message(role="user", text="고객 이력")])
MODELS = {"models": [{"name": LOCAL}]}  # Ollama의 /api/tags 모양


@asynccontextmanager
async def fake_server(answer=MODELS, head="200 OK"):
    """받은 요청을 모두 적고 같은 답만 주는 서버."""
    got: list[str] = []

    async def serve(reader, writer):
        start = await reader.readuntil(b"\r\n\r\n")
        size = 0
        for line in start.decode().lower().split("\r\n"):
            if line.startswith("content-length:"):
                size = int(line.split(":")[1])
        got.append((start + await reader.readexactly(size)).decode())
        body = json.dumps(answer).encode()
        writer.write(
            f"HTTP/1.1 {head}\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
            .encode() + body
        )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    async with server:
        port = server.sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}", got


async def send(llm) -> None:
    """답은 가짜라 읽지 못한다. 글이 어디로 갔는지만 본다."""
    with suppress(Exception):
        await llm.ask(SECRET)


@pytest.fixture
def use_proxy(monkeypatch):
    def use(url: str) -> None:
        for name in ("HTTP_PROXY", "ALL_PROXY", "HTTPS_PROXY"):
            monkeypatch.setenv(name, url)
            monkeypatch.setenv(name.lower(), url)
        for name in ("NO_PROXY", "no_proxy"):
            monkeypatch.delenv(name, raising=False)

    return use


async def test_customer_text_does_not_go_to_proxy(use_proxy):
    async with fake_server() as (proxy, got):
        use_proxy(proxy)
        await send(LocalLLM(LOCAL, DEAD))
    assert got == []


async def test_alive_check_does_not_ask_proxy(use_proxy):
    async with fake_server() as (proxy, got):
        use_proxy(proxy)
        route = Route(inside_only=True, passed=(LOCAL,))
        assert await alive_models(route, DEAD) == set()
    assert got == []


async def test_redirect_is_not_followed():
    """사내 서버가 다른 주소로 넘기라고 해도 고객 글을 보내지 않는다."""
    async with fake_server() as (other, got):
        head = f"307 Temporary Redirect\r\nLocation: {other}/v1/responses"
        async with fake_server(head=head) as (url, _):
            await send(LocalLLM(LOCAL, f"{url}/v1"))
    assert got == []


async def test_asked_address_is_the_called_address():
    async with fake_server() as (url, got):
        route = Route(inside_only=True, passed=(LOCAL,))
        await send(await open_llm(route, f"{url}/v1"))
    assert got[0].startswith("GET /api/tags")
    assert got[1].startswith("POST /v1/responses")


@pytest.mark.parametrize("name", ["qwen3.5", "gpt-6-luna"])
async def test_wrong_name_in_inside_never_builds_outside_model(
    name, monkeypatch
):
    """INSIDE에 크기 없는 이름이나 밖의 이름을 잘못 적은 경우."""

    def fail(*args):
        raise AssertionError("밖의 모델을 만들려 함")

    monkeypatch.setattr(recorder, "GeminiLLM", fail)
    monkeypatch.setattr(recorder, "OpenAILLM", fail)
    monkeypatch.setattr(routes, "INSIDE", {name})
    route = Route(inside_only=True, passed=(name,))
    async with fake_server({"models": [{"name": name}]}) as (url, _):
        assert type(await open_llm(route, f"{url}/v1")) is LocalLLM
    with pytest.raises(NoModel):
        await open_llm(route, DEAD)


@pytest.mark.parametrize("name", [
    "gemma4:cloud", "gemma4:31b-cloud", "gemma4:31B-Cloud",
    " gemma4:31b-cloud ", "gemma4-cloud:latest",
])
@pytest.mark.parametrize("url", [DEAD, "http://10.0.0.5:11434/v1"])
def test_cloud_name_is_refused_at_any_address(name, url):
    with pytest.raises(ValueError, match="회사 밖"):
        LocalLLM(name, url)


def test_open_model_starting_with_gpt_is_local(monkeypatch):
    """gpt-oss는 직접 띄우는 공개 모델이다. 가격을 적어도 밖으로 안 간다."""
    monkeypatch.setitem(PRICES, "gpt-oss:20b", (0, 0, 0))
    monkeypatch.setenv("OPENAI_API_KEY", "dummy")
    assert type(recorder.new_llm("gpt-oss:20b")) is LocalLLM


async def test_alias_of_outside_model_is_refused(monkeypatch):
    """밖에서 도는 모델에 cloud가 없는 별명을 붙여 INSIDE에 적은 경우."""
    name = "helper:4b"
    monkeypatch.setattr(routes, "INSIDE", {name})
    route = Route(inside_only=True, passed=(name,))
    tags = {"models": [
        {"name": name, "remote_host": "https://ollama.com:443"},
    ]}
    async with fake_server(tags) as (url, got):
        with pytest.raises(NoModel):
            await open_llm(route, f"{url}/v1")
    assert not any("고객 이력" in text for text in got)


@pytest.mark.parametrize("answer", [
    None, [], "ok", {}, {"models": None}, {"models": ["a"]},
    {"models": [{}]}, {"data": [{"id": LOCAL}]},
])
async def test_strange_answer_means_not_alive(answer):
    """Ollama의 답이 아니면 꺼진 것으로 본다. 밖의 모델은 그대로 쓴다."""
    route = Route(inside_only=False, passed=(LOCAL, "gpt-6-luna"))
    async with fake_server(answer) as (url, _):
        assert await alive_models(route, f"{url}/v1") == {"gpt-6-luna"}
