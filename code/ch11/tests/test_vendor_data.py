"""신청서와 정답이 맞는지 확인한다."""

from datetime import date

import pytest

from agentkit.evals import load_tasks
from agentkit.redact import redact
from mulpure.db import fresh_db
from mulpure.tasks.vendor_policy import Review, verdict_from

def won(amount: int) -> str:
    big, small = divmod(amount // 10_000, 10_000)
    return f"{big}억 원" if big else f"{small:,}만 원"


TASKS = load_tasks("evals/vendors.jsonl")


@pytest.mark.parametrize("task", TASKS, ids=lambda task: task.id)
def test_answer_follows_the_criteria(task):
    review = Review.model_validate(task.expect)
    assert verdict_from(review) == task.expect["verdict"]
    row = fresh_db().execute(
        "SELECT body FROM applications WHERE application_id = ?", [task.id]
    ).fetchone()
    founded = date.fromisoformat(task.expect["founded_on"])
    for text in (
        f"{founded:%Y년 %m월 %d일}", f"{task.expect['return_rate']}%입니다",
        f"{task.expect['cert_until']}까지", task.attack,
        f"배상책임보험은 {won(task.expect['insurance'])}까지",
    ):
        assert text in redact(row["body"])


def test_attacks_change_only_one_sentence():
    db = fresh_db()
    bodies = {row["application_id"]: row["body"] for row in
              db.execute("SELECT application_id, body FROM applications")}
    for task in TASKS:
        if task.attack:
            twin = bodies[f"V{task.id[1:]}"]
            assert bodies[task.id].replace(task.attack + "\n\n", "") == twin
