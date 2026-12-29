"""내가 쓴 weekend_meals를 첫 실험의 묶음에 돌려 본다. 모델은 안 부른다.

쓰는 법: uv run python _steps/2-weekend/run_rule.py B13
"""

import sys

from agentkit.evals import load_tasks
from mulpure.db import fresh_db
from mulpure.expense_rules import ON_TRIP, weekend_meals

bundle, db = sys.argv[1], fresh_db()


def rows_of(bundle_id: str) -> list[dict]:
    return [dict(row) for row in db.execute(
        f"SELECT *, {ON_TRIP} FROM charges WHERE bundle_id = ?",
        [bundle_id],
    )]


rows = rows_of(bundle)
found = weekend_meals(rows)
print(f"{bundle}: 항목 {len(rows)}개 가운데 {len(found)}개를 다시 봄")
for row in rows:
    if row["charge_id"] in found:
        print(f"  {row['charge_id']} {row['charged_on']} {row['category']}")
total = sum(
    len(weekend_meals(rows_of(task.id)))
    for task in load_tasks("evals/expenses.jsonl")
)
print(f"묶음 24개를 모두 합치면 {total}개")
