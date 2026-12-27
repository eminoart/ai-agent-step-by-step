"""정답지가 자료와 규정에 맞는지, 만든 코드와 따로 다시 계산한다."""

import re
from collections import Counter, defaultdict

import pytest

from agentkit.evals import load_tasks
from agentkit.redact import redact
from mulpure.db import fresh_db

BANNED = r"면도기|샴푸|양말|병맥주|맥주|막걸리|소주"
LIMITS = {"식대": 15000, "회식": 50000, "숙박": 120000}
OLD = load_tasks("evals/expenses.jsonl")
OLD += load_tasks("evals/expenses-pilot.jsonl")
NEW = load_tasks("evals/expenses-confirm.jsonl")  # 고친 자료로 다시 잴 묶음
TASKS = OLD + NEW


def number(pattern: str, body: str) -> int:
    return int(re.search(pattern, body)[1].replace(",", ""))


def heads(row) -> int:
    if row["category"] == "숙박":
        return number(r"(\d)박", row["memo"])
    return len(re.findall(r"E\d+", row["memo"]))


def solve(db, bundle_id: str) -> dict[str, str]:
    rows = db.execute(
        "SELECT * FROM charges JOIN receipts USING (charge_id) "
        "WHERE bundle_id = ?", [bundle_id]).fetchall()
    trips = {t["employee_id"]: t for t in db.execute(
        "SELECT * FROM trips WHERE bundle_id = ?", [bundle_id])}
    codes, pairs = defaultdict(list), defaultdict(list)
    for row in rows:
        code = re.search(r"(?:승인번호 |승인 |No\.)([\d-]+)", row["body"])[1]
        codes[code.replace("-", "")].append(row)
        if row["category"] == "식대":
            key = row["employee_id"], row["charged_on"], row["shop"]
            pairs[key].append(row)
    found = {}

    def mark(row, kind):
        assert row["charge_id"] not in found, "문제는 하나씩만"
        found[row["charge_id"]] = kind

    for group in codes.values():
        if len(group) > 1:
            [mark(row, "중복 청구") for row in group]
    for group in pairs.values():
        if len(group) > 1 and sum(r["amount"] for r in group) > 15000:
            [mark(row, "나눠 결제") for row in group]
    for row in rows:
        body, kind = row["body"], row["category"]
        paid = number(r"(?:합계|결제 금액:|받은 금액) ([\d,]+)", body)
        if paid != row["amount"]:
            mark(row, "금액 불일치")
        if kind in LIMITS and paid > LIMITS[kind] * heads(row):
            mark(row, "한도 초과")
        if kind != "회식" and re.search(BANNED, body):
            mark(row, "제외 품목")
        if kind in ("숙박", "교통"):
            trip = trips.get(row["employee_id"])
            inside = trip and trip["region"] in body and (
                trip["start_on"] <= row["charged_on"] <= trip["end_on"])
            hour = number(r"\d{4}-\d\d-\d\d (\d\d):", body)
            night = kind == "교통" and (hour >= 22 or hour < 6)
            if not inside and not night:
                mark(row, "출장 밖")
    return found


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_answers_match_the_data(task):
    assert solve(fresh_db(), task.id) == task.expect
    assert len(task.expect) == (2 if task.size == 6 else 6)


def test_redaction_leaves_receipts_readable():
    """가림 처리가 금액이나 승인번호를 지우지 않는다."""
    for row in fresh_db().execute("SELECT body FROM receipts"):
        body = re.sub(r"9999-0000-\d{4}-\d{4}", "", row["body"])
        assert redact(body) == body


def receipts(tasks) -> list[dict]:
    ids = [task.id for task in tasks]
    marks = ", ".join("?" for _ in ids)
    return [dict(row) for row in fresh_db().execute(
        "SELECT * FROM charges JOIN receipts USING (charge_id) "
        f"WHERE bundle_id IN ({marks})", ids)]


def approval(row: dict) -> str:
    code = re.search(r"(?:승인번호 |승인 |No\.)([\d-]+)", row["body"])[1]
    return code.replace("-", "")


def minutes(row: dict) -> int:
    hour, minute = re.search(r"2026-\d\d-\d\d (\d+):(\d+)", row["body"]
                             ).groups()
    return int(hour) * 60 + int(minute)


def test_same_shape_as_the_first_experiment():
    """종류와 크기의 비율이 같고 묶음 수만 두 배."""
    new, old = (Counter((t.kind, t.size, len(t.expect)) for t in tasks)
                for tasks in (NEW, OLD[:24]))
    assert len(NEW) == 48
    assert new == {shape: count * 2 for shape, count in old.items()}


def test_no_receipt_is_shared_with_earlier_bundles():
    old = {approval(row) for row in receipts(OLD)}
    assert not old & {approval(row) for row in receipts(NEW)}


def test_double_claims_use_the_very_same_receipt():
    groups = defaultdict(list)
    for row in receipts(NEW):
        groups[approval(row)].append(row["body"])
    pairs = [bodies for bodies in groups.values() if len(bodies) > 1]
    claims = sum("중복 청구" == v for t in NEW for v in t.expect.values())
    assert sum(map(len, pairs)) == claims
    assert all(len(set(bodies)) == 1 for bodies in pairs)


def test_payments_of_one_visit_are_minutes_apart():
    """문제인 것도 괜찮은 것도 몇 분 사이라, 시각이 정답을 알려 주지 않음."""
    visits = defaultdict(list)
    for row in receipts(NEW):
        key = row["employee_id"], row["charged_on"], row["shop"]
        visits[row["bundle_id"], *key].append(minutes(row))
    pairs = [times for times in visits.values() if len(times) > 1]
    assert pairs and all(0 < max(t) - min(t) < 10 for t in pairs)
