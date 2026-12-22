"""3장의 연결 코드를 고치지 않고 다른 언어의 서버에 붙는지 본다."""

import importlib.util
import json
import os

import pytest
from connect import BROKEN, GOOD, MINE, ask, protocol, stuck_file
from langs import JAVA, ROOT, SERVERS, SPRING, is_built, server

from agentkit.loop import StopRun
from agentkit.mcp_client import mcp_tools

OLD, NEW = "2025-11-25", "2026-07-28"
# 장애를 SDK가 하는 대로 두면: (에이전트의 상태, 모델이 읽는 글의 일부)
RAW = {
    "typescript": ("done", "ENOENT"),
    "java (옛 판)": ("예외로 끝남", ""),
    "java (새 판)": ("예외로 끝남", ""),
    "csharp": ("done", "An error occurred invoking 'get_order'."),
    SPRING: ("done", "NoSuchFileException"),
}


@pytest.fixture(params=SERVERS)
def name(request):
    if not is_built(request.param):
        pytest.skip("만들지 않음")
    return request.param


def chapter_3_client():
    """3장의 mcp_client.py 파일 그대로."""
    path = ROOT.parents[1] / "ch03/src/agentkit/mcp_client.py"
    spec = importlib.util.spec_from_file_location("ch03_client", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.mcp_tools


async def test_works_with_chapter_3_client(name):
    ch03 = {"wrap": False, "connect": chapter_3_client()}
    with server(name, GOOD) as target:
        assert await protocol(target) == (
            OLD if name == "java (옛 판)" else NEW)
        good = await ask(target, MINE, **ch03)
        other = await ask(
            target, {**MINE, "customer_id": "C101"}, **ch03)
    assert json.loads(good.text)["status"] == "취소"
    assert other.text == "C101의 주문 가운데 MO-26004이(가) 없음"


async def test_wrong_arguments_say_what_to_fix(name):
    with server(name, GOOD) as target:
        async with mcp_tools(target, {"get_order": "read"}) as tools:
            for wrong in ({}, {"order_no": None}, {"order_no": 7}):
                result = await tools[0].run({"customer_id": "C102", **wrong})
                assert result.is_error and "없음" not in result.text
                # 어느 인자가 왜 틀렸는지 모델이 읽을 수 있다
                assert "order_no" in result.text


async def test_outage_stops_the_agent(name):
    """서버가 문구를 맞추면 3장처럼 감싸지 않아도 멈춘다."""
    with server(name, BROKEN) as target:
        bare = await ask(target, MINE, wrap=False)
        seen = await ask(target, MINE)
    assert bare == seen
    assert (seen.status, seen.text) == ("server_error", "")


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="윈도우에는 없음")
async def test_silent_server_stops_the_agent(name, tmp_path):
    with server(name, stuck_file(tmp_path)) as target:
        bare = await ask(target, MINE, wrap=False, timeout=6)
        seen = await ask(target, MINE, timeout=6)
    assert bare.status.startswith("예외로 끝남")  # guard로는 막지 못한다
    assert (seen.status, seen.note) == ("server_error", "get_order")


@pytest.mark.parametrize("name", ["java (옛 판)", "java (새 판)"])
async def test_client_side_catches_protocol_errors(name):
    if not is_built(name):
        pytest.skip("만들지 않음")
    with server(name, BROKEN, sdk_errors=True) as target:
        seen = await ask(target, MINE)
    assert (seen.status, seen.text) == ("server_error", "")


def test_java_path_uses_this_computers_separator():
    assert len(JAVA[2].split(os.pathsep)) == 2


async def test_outage_as_the_sdk_sends_it(name):
    with server(name, BROKEN, sdk_errors=True) as target:
        seen = await ask(target, MINE, wrap=False)
    status, text = RAW[name]
    assert seen.status.startswith(status) and text in seen.text
    assert seen.status != "server_error"  # 3장의 구분이 듣지 않는다


@pytest.mark.skipif(not is_built(SPRING), reason="만들지 않음")
@pytest.mark.parametrize("setting", ["STREAMABLE", "STATELESS", "MODERN"])
async def test_spring_result_class(setting):
    """옛 판의 결과 클래스는 다 맞고, 새 판의 것은 새 판에서만 맞다."""
    with server(SPRING, BROKEN, spring_protocol=setting,
                spring_profile="trap") as target:
        assert await protocol(target) == (NEW if setting == "MODERN" else OLD)
        assert (await ask(target, MINE)).status == "server_error"
        async with mcp_tools(target, {"always_fails": "read"}) as tools:
            trap = next(t for t in tools if t.name == "always_fails")
            if setting == "MODERN":
                with pytest.raises(StopRun):
                    await trap.run({})
            else:  # 오류가 성공으로 바뀐다
                result = await trap.run({})
                assert not result.is_error
                assert '"isError":true' in result.text


@pytest.mark.skipif(not is_built(SPRING), reason="만들지 않음")
async def test_spring_default_transport_does_not_connect():
    with server(SPRING, GOOD, spring_protocol="SSE") as target:
        assert await protocol(target) == ""
