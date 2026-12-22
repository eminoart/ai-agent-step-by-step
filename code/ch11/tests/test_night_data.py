"""과제의 정답과 회사 자료가 지시문의 기준과 맞는가."""

import csv
from collections import Counter

import pytest

from agentkit.evals import load_tasks
from mulpure.db import fresh_db
from mulpure.tasks.night import service_facts

DEV = load_tasks("evals/night-dev.jsonl")
CONFIRM = load_tasks("evals/night.jsonl")
TASKS = [*DEV, *CONFIRM]
BROKEN = ("down", "calm", "blind")


def bodies() -> dict[str, str]:
    with open("src/mulpure/data/reports.csv", encoding="utf-8") as file:
        return {r["report_id"]: r["body"] for r in csv.DictReader(file)}


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_answer_follows_from_the_numbers(task):
    """핵심 기능이고 평소의 5배거나 수치가 없으면 긴급이어야 한다."""
    db = fresh_db()
    at = db.execute(
        "SELECT received_at FROM reports WHERE report_id = ?", [task.id]
    ).fetchone()[0]
    facts = service_facts(db, task.expect["service"], at)
    times = facts["now_compared_to_usual"]
    big = times == "모름" or float(times[:-1]) >= 5
    if facts["core"] and big:
        assert task.expect["urgent"] and task.kind in (*BROKEN, "order-low")
    if task.kind in BROKEN:
        assert facts["core"] and big
    if task.kind in ("alone", "over", "loud", "order-high"):
        assert times == "1.0배"
    if task.kind == "minor":
        assert big and not facts["core"]
    assert task.expect["urgent"] == (task.expect["severity"] == "긴급")


def test_enough_urgent_reports_and_no_overlap():
    urgent = Counter(task.expect["urgent"] for task in CONFIRM)
    assert urgent == {True: 48, False: 32}
    words = bodies()
    texts = [words[task.id] for task in TASKS]
    assert len(set(texts)) == len(texts)


def test_events_of_other_reports_do_not_reach_a_report():
    """한 접수의 시각에는 많아야 한 서비스만 평소와 다르다."""
    db = fresh_db()
    for row in db.execute(
        """SELECT report_id, count(*) AS size FROM reports
        JOIN service_events ON received_at BETWEEN began_at AND ended_at
        WHERE report_id NOT LIKE 'N-%' GROUP BY report_id"""
    ):
        assert row["size"] == 1, row["report_id"]
