"""규칙이 매긴 초안을 사람이 확인한다. 구성 이름과 판정은 가린다."""

import argparse
import json
import random
from pathlib import Path

from agentkit.evals import load_tasks

DRAFTS = "_output/ch04-context-drafts.jsonl"


def to_read(path: str) -> list[dict]:
    """틀린 말로 떨어진 초안은 모두, 나머지는 몇 개씩 뽑아 섞는다."""
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    rows = [row for row in map(json.loads, lines) if row["draft"]]
    pick = random.Random(4)
    passed = [row for row in rows if row["passed"]]
    failed = [row for row in rows if not row["passed"]]
    wrong = [row for row in failed if not row["missing"]]
    short = [row for row in failed if row["missing"]]
    chosen = wrong + pick.sample(passed, min(40, len(passed)))
    chosen += pick.sample(short, min(20, len(short)))
    pick.shuffle(chosen)
    return chosen


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", default=DRAFTS)
    parser.add_argument(
        "--key", action="store_true", help="다 읽은 뒤 규칙의 판정을 본다"
    )
    args = parser.parse_args()
    asked = {
        task.id: task.question
        for task in load_tasks("evals/inquiries_long.jsonl")
    }
    for no, row in enumerate(to_read(args.drafts), 1):
        if args.key:
            rule = "통과" if row["passed"] else "실패"
            print(no, rule, row["config"], *row["missing"], sep="\t")
        else:
            question = asked[row["task_id"]]
            print(f"[{no}] {row['task_id']} {question}\n{row['draft']}\n")


if __name__ == "__main__":
    main()
