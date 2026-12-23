"""사내 모델로 재는 길. 가짜 서버로 처음부터 끝까지 가 본다."""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from agentkit.llm import PRICES, Message, Reply, Request, Usage
from agentkit.recorder import Recorder
from mulpure.tasks.logs import log_tools

sys.path.insert(0, "evals")
import appendix4_local as local  # noqa: E402
import appendix4_server as watch  # noqa: E402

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


class Got(list):
    """받은 요청들. faults에 (코드, 글)을 넣으면 먼저 그것으로 답한다."""


@pytest.fixture
def server():
    """도구를 한 번 부르게 하고, 결과를 받으면 답하는 가짜 모델 서버."""
    got, faults = Got(), []
    got.faults = faults

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            body = json.loads(self.rfile.read(size))
            got.append((self.path, self.headers["Authorization"], body))
            code, text = faults.pop(0) if faults else (200, "")
            if code != 200:
                self.reply(code, json.dumps({"error": {"message": text}}))
                return
            seen = body["input"][-1].get("type") == "function_call_output"
            self.reply(200, json.dumps({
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
            }))

        def reply(self, code, text):
            reply = text.encode()
            self.send_response(code)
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


async def test_saved_local_run_is_scored_the_same():
    """저장한 응답을 다시 보면 README의 표와 같은 수가 나온다."""
    tasks = local.load_tasks("evals/logs-main.jsonl")
    names = [local.QUIET, local.FINAL]
    path = "recordings/appendix4-local-gemma4-e4b-main.jsonl"
    with Recorder(path, None, "") as recorder:
        results, shrunk = await local.run_all(names, tasks, recorder, 3)
    assert [sum(s.passed for s in results[n]) for n in names] == [19, 38]
    assert shrunk == []


DOWN = (503, "서버가 바쁨")
FINE = (200, "")


@pytest.fixture
def measure(server, tmp_path, monkeypatch):
    """빈 폴더에서 독자의 명령처럼 부른다. 개발용 과제를 한 번씩."""
    (tmp_path / "evals").mkdir()
    (tmp_path / "_output").mkdir()
    shutil.copy("evals/logs-dev.jsonl", tmp_path / "evals")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LOCAL_API_KEY", "")
    monkeypatch.setitem(PRICES, MODEL, (0, 0, 0))

    async def run(*more, url=server[0], live=True):
        where = ["--live", "--url", url] if live else []
        monkeypatch.setattr(sys, "argv", [
            "", "--model", MODEL, "--dev", "--trials", "1", *where, *more])
        await local.main()

    return run


def saved(tmp_path, ending):
    return list((tmp_path / "recordings").glob(f"*{ending}"))


async def test_broken_server_is_not_scored(measure, server, tmp_path):
    """503만 내는 서버에서 '성공 0%'가 나오지 않는다."""
    url, got = server
    got.faults += [DOWN] * 100
    for _ in range(2):  # 다시 쳐도 같다
        with pytest.raises(local.Stopped) as stop:
            await measure()
        assert "첫 호출부터" in str(stop.value)
        assert url in str(stop.value) and "서버가 바쁨" in str(stop.value)
    assert len(got) == 2
    assert not saved(tmp_path, ".part") + saved(tmp_path, ".jsonl")


async def test_goes_on_after_the_server_is_fixed(
    measure, server, tmp_path, capsys
):
    """도중에 고장 나도 고친 뒤 이어 가면 고장이 없던 것과 같다."""
    _, got = server
    await measure("--name", "healthy")
    good = capsys.readouterr().out.split("\n과제 8개")[-1]
    healthy = len(got)

    got.clear()
    got.faults += [FINE] * 5 + [DOWN] * 100
    with pytest.raises(local.Stopped, match="잇달아 3번"):
        await measure()
    assert len(got) == 8
    [part] = [p for p in saved(tmp_path, ".part") if "setup" not in p.name]
    assert "server_error" not in part.read_text(encoding="utf-8")

    got.faults.clear()
    await measure()
    assert capsys.readouterr().out.split("\n과제 8개")[-1] == good
    assert len(got) == healthy + 3  # 받은 답은 다시 부르지 않음
    assert saved(tmp_path, ".part") == []

    await measure(live=False)  # 서버 없이 다시 보기
    assert "\n과제 8개" not in capsys.readouterr().out


async def test_single_failure_still_counts(measure, server, tmp_path):
    """가끔 난 오류는 약속대로 실패로 남긴다."""
    server[1].faults += [FINE] * 2 + [DOWN] * 2 + [FINE] * 2 + [DOWN]
    await measure()
    [path] = saved(tmp_path, ".jsonl")
    assert path.read_text(encoding="utf-8").count("server_error") == 3


@pytest.mark.parametrize("fault, words", [
    ((404, "model not found"), ["404", MODEL, "/v1/responses"]),
    ((401, "Incorrect API key provided: k"), ["401", "LOCAL_API_KEY"]),
    ((400, "request (5000 tokens) exceeds the available context size"),
     ["문맥 길이", "OLLAMA_CONTEXT_LENGTH=32768"]),
    ((400, "bad"), ["거절함(400)", "bad"]),
])
async def test_tells_why_in_korean(measure, server, fault, words):
    url, got = server
    got.faults.append(fault)
    with pytest.raises(local.Stopped) as stop:
        await measure()
    for word in [url, *words]:
        assert word in str(stop.value)
    assert "Incorrect" not in str(stop.value)


async def test_no_server(measure):
    with pytest.raises(local.Stopped, match="연결하지 못함") as stop:
        await measure(url="http://me:secret@127.0.0.1:9/v1?key=secret")
    assert "http://***@127.0.0.1:9/v1?***" in str(stop.value)
    assert "secret" not in str(stop.value)


@pytest.mark.parametrize("url", ["10.0.0.5:11434/v1", "http://", "http://a:b"])
async def test_address_must_be_whole(measure, url):
    with pytest.raises(local.Stopped, match="http://나 https://"):
        await measure(url=url)


async def test_finished_result_is_kept(measure, server, tmp_path):
    """책의 저장 응답을 덮어쓰지 않는다."""
    await measure()
    [path] = saved(tmp_path, ".jsonl")
    before, calls = path.read_bytes(), len(server[1])
    with pytest.raises(local.Stopped, match="--name"):
        await measure()
    assert path.read_bytes() == before and len(server[1]) == calls
    await measure("--name", "우리 회사")
    assert len(saved(tmp_path, ".jsonl")) == 2


async def test_changed_setup_does_not_go_on(
    measure, server, tmp_path, monkeypatch
):
    """주소나 도구 정의가 바뀐 채 이어 가면 두 조건이 섞인다."""
    url, got = server
    got.faults += [FINE] * 5 + [DOWN] * 3
    with pytest.raises(local.Stopped, match="잇달아"):
        await measure()
    calls = len(got)
    with pytest.raises(local.Stopped, match="서버 주소"):
        await measure(url=url.replace("127.0.0.1", "localhost"))
    with monkeypatch.context() as patch:
        patch.setattr(local, "plain", lambda schema: schema)
        with pytest.raises(local.Stopped, match="도구 정의"):
            await measure()
    assert len(got) == calls
    await measure()  # 되돌리면 이어 간다


async def test_screen_shows_no_traceback(server, tmp_path):
    """독자가 치는 명령 그대로. 긴 추적 글 없이 0이 아닌 값으로 끝난다."""
    server[1].faults += [DOWN] * 9
    (tmp_path / "evals").mkdir()
    shutil.copy("evals/logs-dev.jsonl", tmp_path / "evals")
    done = subprocess.run(
        [sys.executable, Path("evals/appendix4_local.py").resolve(),
         "--live", "--dev", "--model", MODEL, "--url", server[0]],
        capture_output=True, text=True, encoding="utf-8", cwd=tmp_path,
        env={**os.environ, "PYTHONUTF8": "1"},
    )
    assert done.returncode == 1 and "Traceback" not in done.stderr
    assert "첫 호출부터" in done.stderr and "모두 48번" in done.stdout


@pytest.mark.parametrize("url, key, openly", [
    ("http://10.0.0.5:11434/v1", "k", True), ("http://model/v1", "k", True),
    ("http://a:b@model/v1", "", True), ("http://10.0.0.5/v1", "", False),
    ("https://model/v1", "k", False), ("http://localhost/v1", "k", False),
    ("http://127.0.0.1:11434/v1", "k", False), ("http://[::1]/v1", "k", False),
])
def test_warns_when_the_key_is_readable(
    url, key, openly, monkeypatch, capsys
):
    assert watch.sends_key_openly(url, key) is openly
    monkeypatch.setenv("LOCAL_API_KEY", key)
    local.local_llm(MODEL, url, think=False)
    assert ("암호화되지 않음" in capsys.readouterr().err) is openly


async def test_tool_schema_script_makes_the_same_text(monkeypatch, capsys):
    """Ollama 대신 저장해 둔 모양을 돌려주면 08-tool-schema.txt와 같다."""
    spec = importlib.util.spec_from_file_location(
        "show_schema", "_steps/3-tool-schema/show_schema.py")
    show_schema = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(show_schema)

    def rendered(tool):
        fields = tool["parameters"]["properties"]
        out = "".join(
            f"{name}:{{" + (
                'enum:[' + ",".join(f'<|"|>{v}<|"|>' for v in field["enum"])
                + '],type:<|"|>STRING<|"|>' if "enum" in field else ""
            ) + "}," for name, field in fields.items()
        )
        return out

    monkeypatch.setattr(show_schema, "rendered", rendered)
    show_schema.main()
    text = Path("_output/08-tool-schema.txt").read_text(encoding="utf-8")
    assert capsys.readouterr().out == text
