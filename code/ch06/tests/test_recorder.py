"""응답 저장: 이름에 들어갈 값과 다시 보기."""

import pytest

from agentkit.llm import Message, Reply, Request, Usage
from agentkit.recorder import MissingRecording, Recorder

ASK = Request(messages=[Message(role="user", text="도마?")])
OTHER = Request(messages=[Message(role="user", text="수건?")])


class CountingLLM:
    model = "가짜"

    def __init__(self):
        self.count = 0

    async def ask(self, request):
        self.count += 1
        return Reply(
            message=Message(role="model", text=f"답 {self.count}"),
            usage=Usage(input=1), model=self.model, seconds=0.1,
        )


async def record(path):
    with Recorder(path, CountingLLM(), "가짜") as recorder:
        for trial in (1, 2):
            run = recorder.run("질문", trial)
            await run.ask(ASK)
            await run.ask(ASK)


async def replay(path, trial, request=ASK, steps=1):
    with Recorder(path, None, "") as recorder:
        run = recorder.run("질문", trial)
        for _ in range(steps):
            reply = await run.ask(request)
        return reply.message.text


async def test_trials_and_steps_have_their_own_reply(tmp_path):
    path = tmp_path / "r.jsonl"
    await record(path)
    assert await replay(path, trial=1) == "답 1"
    assert await replay(path, trial=1, steps=2) == "답 2"
    assert await replay(path, trial=2) == "답 3"


async def test_changed_request_is_not_replayed(tmp_path):
    path = tmp_path / "r.jsonl"
    await record(path)
    with pytest.raises(MissingRecording):
        await replay(path, trial=1, request=OTHER)


async def test_same_run_name_twice_is_refused(tmp_path):
    with pytest.raises(ValueError):
        with Recorder(tmp_path / "r.jsonl", CountingLLM(), "가짜") as r:
            await r.run("질문").ask(ASK)
            await r.run("질문").ask(ASK)


async def test_failed_experiment_keeps_old_file(tmp_path):
    path = tmp_path / "r.jsonl"
    await record(path)
    before = path.read_text(encoding="utf-8")
    with pytest.raises(RuntimeError):
        with Recorder(path, CountingLLM(), "가짜") as recorder:
            await recorder.run("질문").ask(ASK)
            raise RuntimeError("도중에 멈춤")
    assert path.read_text(encoding="utf-8") == before


async def test_stopped_experiment_continues_without_paying_twice(tmp_path):
    path, part = tmp_path / "r.jsonl", tmp_path / "r.part"
    with pytest.raises(RuntimeError):
        with Recorder(path, CountingLLM(), "가짜") as recorder:
            await recorder.run("질문", 1).ask(ASK)
            await recorder.run("고치기 전 이름", 1).ask(ASK)
            raise RuntimeError("도중에 멈춤")
    assert part.exists() and not path.exists()

    llm = CountingLLM()
    with Recorder(path, llm, "가짜") as recorder:
        for trial in (1, 2):
            await recorder.run("질문", trial).ask(ASK)
    assert llm.count == 1  # 이미 받은 1번째 시도는 다시 부르지 않음
    assert await replay(path, trial=1) == "답 1"
    assert not part.exists()
    # 이번 실험이 쓰지 않은 응답은 정식 파일에 넣지 않음
    assert "고치기 전" not in path.read_text(encoding="utf-8")


async def cut_part(tmp_path, lose: int):
    """한 번 멈춘 .part에서 뒤의 lose바이트를 잘라 낸다."""
    path, part = tmp_path / "r.jsonl", tmp_path / "r.part"
    with pytest.raises(RuntimeError):
        with Recorder(path, CountingLLM(), "가짜") as recorder:
            await recorder.run("질문", 1).ask(ASK)
            await recorder.run("질문", 2).ask(ASK)
            raise RuntimeError("도중에 멈춤")
    body = part.read_bytes()
    part.write_bytes(body[:len(body) - lose])
    return path, part, body


# 0은 온전한 파일, 1은 줄바꿈만, 30은 한글이 있는 마지막 줄의 가운데
@pytest.mark.parametrize("lose, asked", [(0, 0), (1, 1), (30, 1)])
async def test_cut_last_line_is_asked_again(tmp_path, lose, asked):
    path, part, body = await cut_part(tmp_path, lose)
    llm = CountingLLM()
    with Recorder(path, llm, "가짜") as recorder:
        kept = part.read_bytes()
        assert body.startswith(kept) and kept.endswith(b"\n")
        for trial in (1, 2):
            await recorder.run("질문", trial).ask(ASK)
    assert llm.count == asked
    assert await replay(path, trial=1) == "답 1"
    assert await replay(path, trial=2) == ("답 1" if asked else "답 2")


async def test_cut_first_line_starts_over(tmp_path):
    path, part, body = await cut_part(tmp_path, 0)
    part.write_bytes(body[:10])
    with Recorder(path, CountingLLM(), "가짜") as recorder:
        await recorder.run("질문", 1).ask(ASK)
    assert await replay(path, trial=1) == "답 1"
