"""단계 파일과 분석이 지금 코드와 어긋나지 않는지."""

import sys
from pathlib import Path

from agentkit.evals import Task
from agentkit.state import RunState

sys.path.insert(0, "evals")
from ch09_why import Run, wrong_items  # noqa: E402

RULES = "src/mulpure/expense_rules.py"


def without_weekend(path: str) -> str:
    """직접 써 보는 함수와 import를 뺀 나머지."""
    text = Path(path).read_text(encoding="utf-8")
    text = text.split("\n\n\ndef weekend_meals")[0]
    return text.replace("from datetime import date\n", "").rstrip()


def test_step_file_only_adds_the_weekend_rule():
    step = f"_steps/2-weekend/{RULES}"
    assert without_weekend(step) == without_weekend(RULES)
    assert "def weekend_meals" in Path(step).read_text(encoding="utf-8")


def test_wrong_items_counts_missed_false_and_blank():
    task = Task(id="C01", question="", kind="독립", size=4,
                expect={"a": "한도 초과", "b": "제외 품목", "c": "출장 밖"})
    final = {"a": "정상", "b": "제외 품목", "d": "출장 밖"}
    assert wrong_items(task, final) == {"a", "c", "d"}
    run = Run("하나+검토", task, {}, final, RunState.start("", ""), {})
    assert run.wrong() == {"a", "c", "d"}
