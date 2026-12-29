"""묻기 명령의 --live는 저장한 응답을 바꾸지 않는다."""

import shutil
import sys
from pathlib import Path

import pytest

from agentkit import recorder
from agentkit.fake import ScriptedLLM
from mulpure.tasks import (
    access, expenses, inquiries, mails, orders, purchase, refunds, rooms,
    rules, stock, vendors
)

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
    monkeypatch.setattr(recorder, "GeminiLLM", lambda *_: llm)
    monkeypatch.setattr(sys, "argv", ["task", *args, "--live"])
    files = list(Path("recordings").glob("*.jsonl"))
    before = [path.read_bytes() for path in files]
    await task.main()
    assert "새로 부른 답" in capsys.readouterr().out
    assert [path.read_bytes() for path in files] == before


# 실행 상태를 파일에 남기는 명령. 하던 실습을 건드리지 않게 빈 폴더에서
STATEFUL = [
    (refunds, ["start", "R-01"]),
    (access, ["start", "A-10"]),
    (purchase, ["start", "P-01"]),
    (vendors, ["start", "V-01"]),
    (rooms, ["start", "RQ-10"]),
    (expenses, ["start", "P01", "--config", "하나"]),
]


@pytest.mark.parametrize("task, args", STATEFUL)
async def test_live_start_saves_only_state(
    task, args, monkeypatch, capsys, tmp_path
):
    llm = ScriptedLLM("새로 부른 답")
    llm.model = "gemini-3.5-flash-lite"  # 비용 계산용
    shutil.copy("delegation.toml", tmp_path)  # 12장부터 표를 읽음
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(recorder, "GeminiLLM", lambda *_: llm)
    monkeypatch.setattr(sys, "argv", ["task", *args, "--live"])
    await task.main()
    assert "새로 부른 답" in capsys.readouterr().out
    files = {path.name for path in tmp_path.iterdir()}
    extra = {"agent.db", "supplier.db", "audit.db", "delegation.toml"}
    assert files - extra == {"mulpure.db"}
