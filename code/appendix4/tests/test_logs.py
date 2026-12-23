"""기록 만들기, 도구, 과제의 정답을 확인한다."""

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from agentkit.evals import load_tasks
from agentkit.fake import ScriptedLLM
from agentkit.llm import Reply, Usage
from mulpure.event_log import make_events, open_log
from mulpure.log_answers import is_right, last_line
from mulpure.tasks import logs
from mulpure.tasks.logs import (
    GROUPS, MAX_INPUT, MAX_ROWS, Shape, answer_logs, limited, log_tools,
    streaks,
)

LOG = open_log()
DAY = {"start": "2026-12-13 00:00", "end": "2026-12-14 00:00"}
FAILED = {**DAY, "kind": "결제", "status": "오류"}
TASKS = [*load_tasks("evals/logs-dev.jsonl"),
         *load_tasks("evals/logs-main.jsonl")]


async def use(name: str, args: dict, shape: Shape = Shape()):
    [found] = [t for t in log_tools(LOG, shape) if t.name == name]
    return await found.run(args)


async def test_same_seed_same_log():
    events = make_events()
    assert events == make_events()
    assert len(events) == 52_428


def test_open_file_is_never_replaced(tmp_path, monkeypatch):
    """윈도우는 열린 파일을 바꾸지 못한다. 두 번째부터는 있는 것을 연다."""
    path = tmp_path / "logs.db"
    first = open_log(path)
    monkeypatch.setattr(Path, "replace", refuse)
    second = open_log(path)
    query = "SELECT count(*) FROM events"
    assert [db.execute(query).fetchone()[0] for db in (first, second)] == [
        52_428, 52_428
    ]
    assert list(tmp_path.iterdir()) == [path]
    first.close()
    second.close()


def test_uses_the_file_another_run_made_first(tmp_path, monkeypatch):
    path = tmp_path / "logs.db"

    def lost_race(self, target):
        shutil.copy(self, target)
        raise PermissionError

    monkeypatch.setattr(Path, "replace", lost_race)
    open_log(path).close()
    assert list(tmp_path.iterdir()) == [path]


def refuse(*_):
    raise PermissionError("열린 파일")


async def test_full_tool_tells_what_is_missing():
    result = json.loads((await use("find_events", FAILED)).text)
    assert len(result["rows"]) == MAX_ROWS
    assert result["matched"] == 211
    assert "161행이 빠짐" in result["note"]


async def test_quiet_tool_says_nothing():
    quiet = Shape(tells_cut=False, counts=False)
    result = json.loads((await use("find_events", FAILED, quiet)).text)
    assert len(result["rows"]) == MAX_ROWS
    assert set(result) == {"columns", "rows"}


async def test_plain_notice_has_no_count():
    plain = Shape(counts=False)
    result = json.loads((await use("find_events", FAILED, plain)).text)
    assert result["note"] == "행이 더 있지만 앞의 50행에서 자름"


async def test_no_cut_no_note():
    result = json.loads(
        (await use("find_events", {**FAILED, "store": "하늘점"})).text
    )
    assert "note" not in result


async def test_uncut_tool_refuses_what_does_not_fit():
    everything = Shape(max_rows=None, tells_cut=False, counts=False)
    result = await use("find_events", FAILED, everything)
    assert len(json.loads(result.text)["rows"]) == 211
    assert (await use("find_events", DAY, everything)).is_error


async def test_count_by_code():
    args = {**FAILED, "group_by": "매장"}
    result = json.loads((await use("count_events", args)).text)
    assert result["total"] == 211
    assert result["groups"][0] == "사랑점: 188건"


@pytest.mark.parametrize("bad", [
    {"group_by": "account; DROP TABLE events"},
    {"group_by": "비밀번호"},
    {"group_by": "매장", "store": "x' OR '1'='1"},
    {"group_by": "매장", "start": "어제"},
    {"group_by": "매장", "end": "2026-12-01 00:00"},
])
async def test_only_listed_words_reach_sql(bad):
    assert (await use("count_events", {**DAY, **bad})).is_error


async def test_values_are_not_sql():
    args = {**DAY, "account": "x' OR '1'='1"}
    assert json.loads((await use("find_events", args)).text)["rows"] == []


async def test_log_is_read_only():
    """연결 안에서 설정을 풀어도 쓸 수 없다."""
    LOG.execute("PRAGMA query_only = OFF")
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        LOG.execute("DELETE FROM events")


@pytest.mark.parametrize("start, end", [
    ("2026-02-30 00:00", "2026-12-14 00:00"),
    ("2026-12-07 00:00", "2026-99-99 99:99"),
    ("2026-12-13 00:00", "2026-12-13 24:00"),
])
async def test_refuses_dates_not_on_the_calendar(start, end):
    args = {"group_by": "매장", "start": start, "end": end}
    result = await use("count_events", args)
    assert result.is_error and "달력에 없는" in result.text


async def test_reads_one_row_more_than_it_sends(monkeypatch):
    """5만 행이 맞아도 51행만 읽고, 수는 데이터베이스가 센다."""
    read = []

    def spy(db, sql, values):
        rows = limited(db, sql, values)
        read.append(len(rows))
        return rows

    monkeypatch.setattr(logs, "limited", spy)
    week = {"start": "2026-12-07 00:00", "end": "2026-12-15 00:00"}
    result = json.loads((await use("find_events", week)).text)
    assert result["matched"] == 52_428
    assert read == [MAX_ROWS + 1, 1]


@pytest.mark.parametrize("name, more", [
    ("find_events", {}), ("count_events", {"group_by": "매장"}),
    ("find_login_streaks", {"least": 5}),
])
async def test_refuses_to_scan_too_much(name, more, monkeypatch):
    monkeypatch.setattr(logs, "MAX_COUNT", 100)
    result = await use(name, {**DAY, **more}, Shape(streaks=True))
    assert result.is_error and "100행을 넘음" in result.text


async def test_stops_a_slow_query(monkeypatch):
    monkeypatch.setattr(logs, "MAX_SECONDS", 0.0)
    args = {**DAY, "group_by": "매장"}
    result = await use("count_events", args)
    assert result.is_error and "오래 걸림" in result.text
    monkeypatch.undo()
    assert count("at LIKE '2026%'") == 52_428  # 제한이 남지 않음
    assert not (await use("count_events", args)).is_error


async def test_streaks_need_success_right_after():
    rows = [("t", "a", s) for s in ["오류"] * 5 + ["정상"]]
    rows += [("t", "b", s) for s in ["오류"] * 5]
    rows += [("t", "c", s) for s in ["오류"] * 4 + ["정상", "오류", "정상"]]
    assert streaks(rows, 5) == ["a: 5번 실패, t에 성공"]


async def test_stops_when_too_much_was_sent():
    class Heavy(ScriptedLLM):
        async def ask(self, request) -> Reply:
            reply = await super().ask(request)
            return reply.model_copy(update={"usage": Usage(input=MAX_INPUT)})

    llm = Heavy([("find_events", DAY)])
    state = await answer_logs("질문", llm, LOG)
    assert state.status == "token_limit"
    assert state.finished_calls() == []


def count(where: str) -> int:
    query = f"SELECT count(*) FROM events WHERE {where}"
    return LOG.execute(query).fetchone()[0]


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
async def test_expected_answer_comes_from_the_log(task):
    """과제 파일의 정답을 기록에서 다시 계산해 맞춰 본다."""
    assert count(task.where) == task.rows
    want = task.expect
    if "count" in want:
        assert task.rows == want["count"]
    if "accounts" in want:
        rows = LOG.execute(
            "SELECT at, account, status FROM events"
            f" WHERE {task.where} ORDER BY at, event_id"
        )
        names = {line.split(":")[0] for line in streaks(rows, 5)}
        assert names == set(want["accounts"])
    if by := getattr(task, "by", None):
        rows = LOG.execute(
            f"SELECT {by} AS name, count(*) AS n FROM events"
            f" WHERE {task.where} GROUP BY 1 ORDER BY 2 DESC LIMIT 2"
        ).fetchall()
        assert rows[0]["n"] > rows[1]["n"]
        assert rows[0]["name"].endswith(
            want.get("time") or want["stores"][0]
        )
    if task.group == "언제부터":
        first = LOG.execute(
            f"SELECT {GROUPS['10분']} AS t, count(*) AS n FROM events"
            f" WHERE {task.where} AND store = ? GROUP BY 1"
            " HAVING n >= 5 ORDER BY 1", want["stores"],
        ).fetchone()
        assert first["t"].endswith(want["time"])


@pytest.mark.parametrize("line, expect, right", [
    ("사랑점, 12-13 21:40", {"stores": ["사랑점"], "time": "12-13 21:40"}, 1),
    ("사랑점, 12-13 21:51", {"stores": ["사랑점"], "time": "12-13 21:40"}, 0),
    ("사랑점, 하늘점, 12-13 21:40",
     {"stores": ["사랑점"], "time": "12-13 21:40"}, 0),
    ("1,392건", {"count": 1392}, 1),
    ("50건", {"count": 135}, 0),
    ("u-0107", {"accounts": ["u-0107", "u-0288"]}, 0),
    ("u-0288,u-0107", {"accounts": ["u-0107", "u-0288"]}, 1),
    ("0건", {"none": "해당 없음"}, 1),
    ("0건", {"none": "확인 못 함"}, 0),
    ("해당 없음", {"accounts": [], "none": "해당 없음"}, 1),
    ("", {"accounts": [], "none": "해당 없음"}, 0),
])
async def test_grading(line, expect, right):
    assert is_right(line, expect) == bool(right)


async def test_reads_last_answer_line():
    assert last_line("답: 1건\n다시 봄\n**답:** 2건") == "2건"
    assert last_line("2건입니다") == ""
