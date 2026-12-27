"""상한과 스위치: 도구를 실행하기 전에 멈추고, 이어 할 수 있다."""

import sqlite3
import sys

import pytest

from agentkit import limits
from agentkit.fake import ScriptedLLM
from agentkit.limits import Cap, Guard, Meter, Switch, with_limits
from agentkit.loop import StopRun, make_dispatch, run_agent
from agentkit.state import RunState
from agentkit.store import open_agent_db
from agentkit.tools import tool

MODEL = "gemini-3.5-flash-lite"
WIDE = Cap(dollars=100, seconds=100)
ONE_CALL = (10 * 0.30 + 5 * 2.50) / 1_000_000  # 가짜 모델 호출 하나


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def bench():
    """부를 때마다 세는 도구 하나와 상한 장치."""
    done = []

    @tool(effect="write")
    def ring() -> str:
        """종을 친다."""
        done.append(1)
        return "침"

    return open_agent_db(":memory:"), Clock(), [ring], done


async def go(bench, per_run=WIDE, total=WIDE, run_id="a", state=None,
             llm=None, also=None, group="밤"):
    db, clock, tools, _ = bench
    meter = Meter(db, group, MODEL, clock)
    guard = Guard(Switch(db), meter, per_run, total)
    state = state or RunState.start("", "종을 쳐", run_id=run_id)
    return await run_agent(
        state, llm or ScriptedLLM([("ring", {})], "끝"), tools,
        with_limits(make_dispatch(tools), guard), watch=meter.watcher(also),
    )


async def test_under_the_caps_nothing_changes(bench):
    state = await go(bench)
    assert (state.status, len(bench[3])) == ("done", 1)
    spent = Meter(bench[0], "밤", MODEL).total().dollars
    assert spent == pytest.approx(ONE_CALL * 2)


async def test_run_cap_stops_before_the_tool(bench):
    state = await go(bench, per_run=Cap(ONE_CALL, 100))
    assert (state.status, bench[3]) == ("run_budget", [])
    assert [call.name for call in state.pending] == ["ring"]


async def test_total_cap_counts_every_run_and_survives_restart(bench):
    total = Cap(ONE_CALL * 2.5, 100)
    first = await go(bench, total=total)
    second = await go(bench, total=total, run_id="b")  # Meter를 새로 만듦
    assert (first.status, second.status) == ("done", "total_budget")
    assert len(bench[3]) == 1


async def test_next_night_starts_from_zero(bench):
    total = Cap(ONE_CALL * 2.5, 100)
    await go(bench, total=total)
    state = await go(bench, total=total, run_id="b", group="다음 밤")
    assert state.status == "done"


async def test_time_cap(bench):
    def slow(state):
        bench[1].now += 60

    llm = ScriptedLLM([("ring", {})], [("ring", {})], "끝")
    state = await go(bench, per_run=Cap(100, 50), llm=llm, also=slow)
    # 첫 걸음 뒤에 흐른 60초는 도구가 끝난 때 적힘
    assert (state.status, len(bench[3])) == ("run_budget", 1)
    assert "초" in state.note


async def test_switch_stops_and_run_continues_from_same_place(bench):
    switch = Switch(bench[0])

    def press(state):
        if state.pending:
            switch.set(True, "E104", "점검")

    state = await go(bench, also=press)
    assert (state.status, bench[3]) == ("stop_switch", [])
    assert "E104" in state.note
    switch.set(False, "E104", "끝")
    loaded = RunState.model_validate_json(state.model_dump_json())
    state = await go(bench, state=loaded, llm=ScriptedLLM("끝"))
    assert (state.status, len(bench[3])) == ("done", 1)


def test_unreadable_switch_stops_too(bench):
    db = bench[0]
    guard = Guard(Switch(db), Meter(db, "밤", MODEL), WIDE, WIDE)
    db.execute("DROP TABLE switch")
    with pytest.raises(sqlite3.OperationalError, match="switch"):
        guard.check()


def test_command_turns_it_on_and_off(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["limits", *args])
        limits.main()

    run("stop", "--by", "E104", "--why", "점검")
    guard = Guard(
        Switch(open_agent_db()), Meter(open_agent_db(), "밤", MODEL),
        WIDE, WIDE,
    )
    with pytest.raises(StopRun):
        guard.check()
    run("go", "--by", "E104", "--why", "끝")
    guard.check()
    results = [r["action"] for r in limits.open_audit().rows()]
    assert results == ["stop", "go"]
    with pytest.raises(SystemExit):
        run("stop")
