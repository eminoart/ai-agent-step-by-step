"""추적은 가리고 지운다. 감사 기록은 남고, 고치면 드러난다."""

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from agentkit.approval import ApprovalDesk
from agentkit.fake import ScriptedLLM
from agentkit.loop import StopRun, make_dispatch, run_agent
from agentkit.state import RunState
from agentkit.store import RunStore, open_agent_db
from agentkit.tools import tool
from agentkit.tracing import (
    AuditLog, Tracer, digest, show_run, tidy, with_audit
)
from mulpure.db import fresh_db
from mulpure.tasks.refunds import new_refund, refund_dispatch, refund_tools
from mulpure.tasks.stock import answer_stock

PHONE = "000-0000-1101"
REFUND = {
    "request_id": "R-02", "quantity": 4, "reason": "변심", "amount": 30_000
}


@tool(effect="write")
def note(text: str) -> str:
    """적는다."""
    return f"적음: {text}"


def new_log() -> AuditLog:
    return AuditLog(sqlite3.connect(":memory:"))


async def traced(db, content=True, now=lambda: datetime.now(UTC)):
    state = RunState.start("", "적어", run_id="a")
    tracer = Tracer(db, "비서", "가짜", content=content, now=now)
    watch = RunStore(db).watcher(tracer.watcher(state))
    llm = ScriptedLLM([("note", {"text": PHONE})], "끝")
    return await run_agent(state, llm, [note], watch=watch)


async def test_steps_are_kept_in_order_with_masked_content():
    db = open_agent_db(":memory:")
    await traced(db)
    rows = db.execute("SELECT * FROM spans ORDER BY id").fetchall()
    assert [row["name"] for row in rows] == [
        "chat 가짜", "execute_tool note", "chat 가짜", "invoke_agent 비서",
    ]
    text = " ".join(row["detail"] for row in rows)
    assert "전화번호 가림" in text and PHONE not in text
    assert [row["input_tokens"] for row in rows] == [10, 0, 10, 0]
    assert show_run(db, "a").splitlines()[1].startswith("invoke_agent")


async def test_content_is_not_kept_unless_asked():
    db = open_agent_db(":memory:")
    await traced(db, content=False)
    details = db.execute("SELECT DISTINCT detail FROM spans").fetchall()
    assert [row[0] for row in details] == [""]


async def test_task_without_run_id_can_be_traced_too():
    # 1장의 업무는 고치지 않았다. 이름은 루프가 붙인다
    db = open_agent_db(":memory:")
    tracer = Tracer(db, "재고", "가짜")
    watch = tracer.watcher(RunState.start("", ""))
    state = await answer_stock("?", ScriptedLLM("답"), fresh_db(),
                               watch=watch)
    names = {row[0] for row in db.execute("SELECT run_id FROM spans")}
    assert names == {state.meta["run_id"]}


async def test_old_traces_and_states_are_really_gone(tmp_path):
    path = tmp_path / "agent.db"
    db = open_agent_db(path)
    ApprovalDesk(db)
    past = datetime.now(UTC) - timedelta(days=31)
    await traced(db, now=lambda: past)
    db.execute(
        """INSERT INTO approvals (run_id, call_id, tool, args,
        policy_version, fingerprint, reason, status, expires_at, decided_by)
        VALUES ('a', 'c', 'note', '{"t": "비밀글"}', '1', 'f', '비밀글',
        'used', ?, 'E101')""", [past.isoformat()],
    )
    db.commit()
    assert tidy(db, days=60) == 0
    assert tidy(db, days=30) == 4
    assert db.execute("SELECT count(*) FROM runs").fetchone()[0] == 0
    ticket = db.execute("SELECT * FROM approvals").fetchone()
    assert ticket["decided_by"] == "E101"
    db.close()
    assert "비밀글".encode() not in path.read_bytes()
    assert PHONE.encode() not in path.read_bytes()


def test_audit_rows_cannot_be_changed_through_sql():
    log = new_log()
    log.add("a", "E101", "note", "N-01", "함")
    for sql in ("UPDATE audit SET actor = 'E102'", "DELETE FROM audit"):
        with pytest.raises(sqlite3.IntegrityError, match="감사 기록"):
            log.db.execute(sql)


@pytest.mark.parametrize("sql", [
    "UPDATE audit SET actor = 'E999' WHERE id = 2",
    "DELETE FROM audit WHERE id = 2",
])
def test_change_by_someone_with_the_file_is_found(sql):
    log = new_log()
    for number in range(1, 4):
        log.add("a", "E101", "note", f"N-0{number}", "함")
    assert log.broken() == 0
    log.db.execute("DROP TRIGGER audit_no_update")
    log.db.execute("DROP TRIGGER audit_no_delete")
    log.db.execute(sql)
    assert log.broken() == 2


def test_rows_cannot_be_swapped_by_insert():
    log = new_log()
    log.add("a", "E101", "note", "N-01", "함")
    with pytest.raises(sqlite3.IntegrityError, match="바꿔 넣을 수 없음"):
        log.db.execute("INSERT OR REPLACE INTO audit SELECT * FROM audit")
    log.add("a", "E101", "note", "N-02", "함")
    assert len(log.rows()) == 2 and log.broken() == 0


def test_dropped_table_is_not_made_again(tmp_path):
    path = tmp_path / "audit.db"
    log = AuditLog(sqlite3.connect(path))
    log.add("a", "E101", "note", "N-01", "함")
    log.db.execute("DROP TABLE audit")
    log.db.close()
    for _ in range(2):  # 다시 열어도 빈 표로 덮지 않음
        with pytest.raises(RuntimeError, match="사라짐"):
            AuditLog(sqlite3.connect(path))


def test_last_row_rewritten_with_its_hash_is_not_found():
    # 마지막 해시를 밖에 적어 두지 않으면 알 수 없는 것
    log = new_log()
    for number in range(1, 4):
        log.add("a", "E101", "note", f"N-0{number}", "함")
    last = log.rows()[-1]["hash"]
    log.db.execute("DROP TRIGGER audit_no_update")
    values = list(log.rows()[-1])[1:-1]
    values[2] = "E999"
    log.db.execute("UPDATE audit SET actor = 'E999', hash = ? WHERE id = 3",
                   [digest(values)])
    assert log.broken() == 0 and log.rows()[-1]["hash"] != last


def test_all_hashes_made_again_are_not_found():
    # 해시에 비밀 키가 없어, 파일을 쓸 수 있으면 뒤를 모두 다시 이을 수 있다
    log = new_log()
    for number in range(1, 5):
        log.add("a", "E101", "note", f"N-0{number}", "함")
    log.db.execute("DROP TRIGGER audit_no_update")
    log.db.execute("UPDATE audit SET target = 'N-99' WHERE id = 2")
    assert log.broken() == 2
    previous = ""
    for row in log.rows():
        values = [*list(row)[1:-2], previous]
        previous = digest(values)
        log.db.execute("UPDATE audit SET previous = ?, hash = ? WHERE id = ?",
                       [values[-1], previous, row["id"]])
    assert log.broken() == 0


def test_cutting_the_tail_is_not_found():
    # 해시만으로는 모른다. 마지막 해시를 다른 곳에도 적어 두어야 한다
    log = new_log()
    for number in range(1, 4):
        log.add("a", "E101", "note", f"N-0{number}", "함")
    log.db.execute("DROP TRIGGER audit_no_delete")
    log.db.execute("DELETE FROM audit WHERE id = 3")
    assert log.broken() == 0


async def test_stopped_action_is_written_without_its_content():
    async def refuse(call, state):
        raise StopRun("stop_switch", PHONE)

    log = new_log()
    dispatch = with_audit(refuse, log, [note], "비서", lambda *_: "N-01")
    state = RunState.start("", "적어", run_id="a")
    llm = ScriptedLLM([("note", {"text": PHONE})])
    await run_agent(state, llm, [note], dispatch)
    assert [r["result"] for r in log.rows()] == [
        "시작", "멈춤(stop_switch)"
    ]
    assert PHONE not in str([tuple(row) for row in log.rows()])


async def test_nothing_is_done_when_the_log_cannot_be_written():
    log, done = new_log(), []
    log.db.execute("DROP TABLE audit")

    @tool(effect="write")
    def act() -> str:
        """한다."""
        done.append(1)
        return "함"

    dispatch = with_audit(
        make_dispatch([act]), log, [act], "비서", lambda *_: ""
    )
    with pytest.raises(sqlite3.OperationalError):
        await run_agent(
            RunState.start("", "해"), ScriptedLLM([("act", {})]), [act],
            dispatch,
        )
    assert done == []


async def test_approver_of_a_refund_is_kept():
    """6장의 환불에도 고치지 않고 붙는다. 승인자까지 남는다."""
    db, log = fresh_db(), new_log()
    desk = ApprovalDesk(open_agent_db(":memory:"))
    dispatch = with_audit(
        refund_dispatch(db, desk), log, refund_tools(db), "refund-agent",
        lambda call, state: state.meta["request_id"],
        lambda call, state: desk.latest(
            state.meta["run_id"], call.id
        ).decided_by,
    )
    state = new_refund("R-02")
    await run_agent(
        state, ScriptedLLM([("refund", REFUND)]), refund_tools(db), dispatch
    )
    assert state.status == "needs_approval"
    desk.decide(1, True, "E103")
    await run_agent(state, ScriptedLLM("끝"), refund_tools(db), dispatch)
    rows = [(r["result"], r["approved_by"]) for r in log.rows()]
    assert rows == [
        ("시작", ""), ("멈춤(needs_approval)", ""),
        ("시작", ""), ("함", "E103"),
    ]
