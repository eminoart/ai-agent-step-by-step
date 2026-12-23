"""사내 모델로 재는 길. 가짜 서버로 처음부터 끝까지 가 본다."""

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from agentkit.llm import PRICES, Message, Reply, Request, Usage
from agentkit.recorder import Recorder
from mulpure.tasks.logs import log_tools

sys.path.insert(0, "evals")
import appendix4_local as local  # noqa: E402

MODEL = "회사모델:1b"
CALL = {
    "type": "function_call", "id": "f1", "call_id": "c1",
    "name": "find_events", "status": "completed",
    "arguments": json.dumps({
        "start": "2026-12-11 00:00", "end": "2026-12-12 00:00",
        "kind": "결제", "store": "마루점", "status": "오류",
    }),
}
ANSWER = {
    "type": "message", "id": "m1", "role": "assistant",
    "status": "completed", "content": [
        {"type": "output_text", "text": "답: 410건", "annotations": []},
    ],
}


@pytest.fixture
def server():
    """도구를 한 번 부르게 하고, 결과를 받으면 답하는 가짜 모델 서버."""
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            body = json.loads(self.rfile.read(size))
            got.append((self.path, self.headers["Authorization"], body))
            seen = body["input"][-1].get("type") == "function_call_output"
            reply = json.dumps({
                "id": "r1", "object": "response", "created_at": 0,
                "status": "completed", "model": body["model"],
                "output": [ANSWER if seen else CALL],
                "parallel_tool_calls": True, "tool_choice": "auto",
                "tools": [], "usage": {
                    "input_tokens": 100 * len(body["input"]),
                    "output_tokens": 5, "total_tokens": 0,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
            }).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(reply)))
            self.end_headers()
            self.wfile.write(reply)

        def log_message(self, *_):
            pass

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}/v1", got
    http.shutdown()
    http.server_close()


async def test_measures_at_a_given_address(server, tmp_path, monkeypatch):
    url, got = server
    monkeypatch.setitem(PRICES, MODEL, (0, 0, 0))
    monkeypatch.setenv("LOCAL_API_KEY", "company-key")
    [task] = [t for t in local.load_tasks("evals/logs-main.jsonl")
              if t.id == "t08"]
    names = [local.QUIET, local.FINAL]
    path = tmp_path / "local.jsonl"

    llm = local.local_llm(MODEL, url, think=False)
    with Recorder(path, llm, MODEL) as recorder:
        results, shrunk = await local.run_all(names, [task], recorder, 2)
    assert [s.passed for name in names for s in results[name]] == [True] * 4
    assert shrunk == []
    where, key, body = got[0]
    assert where == "/v1/responses" and body["model"] == MODEL
    assert key == "Bearer company-key"
    assert body["reasoning"] == {"effort": "none"}

    count = len(got)
    with Recorder(path, None, "") as recorder:  # 서버 없이 다시 보기
        again, _ = await local.run_all(names, [task], recorder, 2)
    assert again == results and len(got) == count


async def test_choices_reach_the_model(server):
    """고를 값이 anyOf 안에 숨지 않는다. 뜻은 그대로다."""
    url, got = server
    llm = local.local_llm(MODEL, url, think=False)
    tools = [t.spec for t in log_tools(None)]
    await llm.ask(Request(tools=tools, messages=[
        Message(role="user", text="안녕")]))
    for tool in got[0][2]["tools"]:
        assert "anyOf" not in json.dumps(tool)
        fields = tool["parameters"]["properties"]
        assert fields["kind"]["enum"][0] == "결제"
        assert "kind" not in tool["parameters"]["required"]
    assert "anyOf" in json.dumps(tools[0].parameters)  # 원본은 그대로


async def test_notices_when_the_server_drops_the_front():
    class Run:
        model, seconds = MODEL, 0.0

        def __init__(self, counts):
            self.counts = iter(counts)

        async def ask(self, _):
            usage = Usage(input=next(self.counts))
            return Reply(message=Message(role="model"),
                               usage=usage, model=MODEL, seconds=0)

    for counts, shrank in (([10, 20, 30], False), ([10, 20, 15], True),
                           ([10, 0, 20], False)):
        run = local.Watched(Run(counts))
        for _ in counts:
            await run.ask(None)
        assert run.shrank is shrank


@pytest.mark.parametrize("line, missing", [
    ("나루점, 14:20", True), ("나루점, 12-07 14:20", False),
    ("나루점, 15:20", False), ("사랑점, 14:20", False),
    ("나루점", False), ("", False),
])
def test_counts_answers_missing_only_the_date(line, missing):
    expect = {"stores": ["나루점"], "time": "12-07 14:20"}
    assert local.only_date_missing(line, expect) is missing
