"""묻기 명령의 --live는 저장한 응답을 바꾸지 않는다."""

import sys
from pathlib import Path

import pytest

from agentkit import recorder
from agentkit.fake import ScriptedLLM
from mulpure.tasks import inquiries, mails, orders, rules, stock

# 뒤 장은 (업무 모듈, 명령 인자)를 더한다
COMMANDS = [
    (stock, ["편백 도마 있어요?"]),
    (rules, ["E101", "연차 며칠이에요?"]),
    (orders, ["C101", "언제 와요?"]),
    (inquiries, ["Q-102"]),
    (mails, ["V-101"]),
]


@pytest.mark.parametrize("task, args", COMMANDS)
async def test_live_ask_keeps_recordings(task, args, monkeypatch, capsys):
    llm = ScriptedLLM("새로 부른 답")
    llm.model = "gemini-3.5-flash-lite"  # 비용 계산용
    monkeypatch.setattr(recorder, "GeminiLLM", lambda: llm)
    monkeypatch.setattr(sys, "argv", ["task", *args, "--live"])
    files = list(Path("recordings").glob("*.jsonl"))
    before = [path.read_bytes() for path in files]
    await task.main()
    assert "새로 부른 답" in capsys.readouterr().out
    assert [path.read_bytes() for path in files] == before
