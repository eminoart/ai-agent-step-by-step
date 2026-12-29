"""나누는 대신 해 볼 수 있는 것: 여러 번 풀어 다수결, 코드로 견주기."""

import argparse
import asyncio
import sqlite3
from collections import Counter

from ch09_setup import (
    BASE, TRIALS, attempt_with, save_log, show_all
)

from agentkit.evals import Score, load_tasks, run_trials, save_scores
from agentkit.recorder import open_recorder
from agentkit.state import RunState
from agentkit.team import Team
from mulpure.tasks.expenses import (
    CHECK, Case, lead_and_workers, one_with_review, read_findings
)


async def three_votes(team: Team, case: Case) -> RunState:
    """에이전트 하나가 따로 세 번 풀고, 항목마다 많은 판정을 고른다."""
    cases = [Case(copy_db(case.db), case.bundle) for _ in range(3)]
    states = await team.run_together([
        one.job("담당", CHECK, "묶음을 대조해 주세요.") for one in cases
    ])
    votes: dict[str, list[dict]] = {}
    for one in cases:
        for row in read_findings(one.db, case.bundle):
            votes.setdefault(row["charge_id"], []).append(row)
    for rows in votes.values():
        [(verdict, _)] = Counter(r["verdict"] for r in rows).most_common(1)
        row = next(r for r in rows if r["verdict"] == verdict)
        case.db.execute(
            "INSERT INTO findings "
            "(charge_id, approval_no, paid, note, verdict) "
            "VALUES (:charge_id, :approval_no, :paid, :note, :verdict)", row
        )
    return next((s for s in states if s.status != "done"), states[0])


def copy_db(db: sqlite3.Connection) -> sqlite3.Connection:
    copy = sqlite3.connect(":memory:")
    copy.row_factory = sqlite3.Row
    db.backup(copy)
    return copy


CONFIGS = {  # 구성, 코드로 견주기
    "하나 세 번": (three_votes, False),
    "하나+검토+코드": (one_with_review, True),
    "조율+작업자+코드": (lead_and_workers, True),
}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    mark, trials = ("-pilot", 2) if args.pilot else ("", TRIALS)
    tasks = load_tasks(f"evals/expenses{mark}.jsonl")
    results: dict[str, list[Score]] = {}
    log: list[dict] = []
    # 견줄 '하나+검토'는 첫 실험의 응답을 다시 본다
    first = f"recordings/ch09-team{mark}.jsonl"
    with open_recorder(first, live=False) as recorder:
        results[BASE] = await run_trials(
            BASE, tasks, attempt_with(BASE, one_with_review, log),
            recorder, trials,
        )
    path = f"recordings/ch09-instead{mark}.jsonl"
    with open_recorder(path, args.live) as recorder:
        for name, (config, match) in CONFIGS.items():
            results[name] = await run_trials(
                name, tasks, attempt_with(name, config, log, match),
                recorder, trials,
            )
    save_scores(f"_output/ch09-instead{mark}-scores.jsonl", results)
    save_log(f"_output/ch09-instead{mark}-items.jsonl", log)

    print(f"{recorder.model}, 묶음 {len(tasks)}개 x {trials}회, ", end="")
    print(f"{recorder.recorded_on} 실행")
    show_all(tasks, results, log)


if __name__ == "__main__":
    asyncio.run(main())
