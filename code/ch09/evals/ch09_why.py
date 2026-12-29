"""새 실험의 두 구성이 무엇을 놓쳤고 일을 어떻게 나눴는지 센다.

모델은 새로 부르지 않는다. ch09_confirm.py의 응답을 다시 본다.
고른 구성을 설명하는 데만 쓴다. 여기서 본 것으로 기준을 바꾸지 않는다.
"""

import asyncio
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Connection

from ch09_confirm import NAMES, PATH
from ch09_handoff import pairs_in
from ch09_setup import TRIALS, attempt_with

from agentkit.evals import Task, load_tasks, run_trials
from agentkit.llm import Usage, cost_usd
from agentkit.recorder import Recorder, open_recorder
from agentkit.state import RunState
from mulpure.db import connect, fresh_db
from mulpure.expense_rules import settle
from mulpure.tasks.expenses import CONFIGS, read_findings

LOOK = "C36"  # 두 구성이 다섯 번 모두 실패한 묶음


@dataclass
class Run:
    """실행 하나. said는 모델의 기록, final은 코드가 끝낸 판정.

    workers는 작업자의 기록만으로 코드가 끝냈을 때의 판정이다.
    """

    name: str
    task: Task
    said: dict[str, dict]
    final: dict[str, str]
    state: RunState
    workers: dict[str, str]

    def wrong(self) -> set[str]:
        return wrong_items(self.task, self.final)

    def groups(self) -> list[list[str]]:
        """조율 담당이 작업자마다 맡긴 항목."""
        return [
            ids for call, result in self.state.finished_calls()
            if call.name == "assign" and not result.is_error
            for ids in call.args["groups"]
        ]


def wrong_items(task: Task, verdicts: dict[str, str]) -> set[str]:
    """정답과 다르거나 기록이 없는 항목."""
    return {
        one for one in {*verdicts, *task.expect}
        if verdicts.get(one) != task.expect.get(one, "정상")
    }


def settled(db: Connection, bundle: str) -> dict[str, str]:
    """지금 기록의 사본을 코드가 끝낸 판정. 원래 기록은 그대로다."""
    copy = connect(":memory:")
    db.backup(copy)
    settle(copy, bundle)
    rows = read_findings(copy, bundle)
    return {row["charge_id"]: row["verdict"] for row in rows}


async def replay(
    recorder: Recorder, tasks: list[Task], name: str
) -> list[Run]:
    runs = []

    async def attempt(task, llm):
        async def config(team, case):
            together, workers = team.run_together, {}

            async def then_look(jobs):
                done = await together(jobs)
                workers.update(settled(case.db, case.bundle))
                return done

            team.run_together = then_look
            state = await CONFIGS[name](team, case)
            rows = read_findings(case.db, case.bundle)
            runs.append(Run(
                name, task, {row["charge_id"]: row for row in rows},
                settled(case.db, case.bundle), state, workers,
            ))
            return state

        return await attempt_with(name, config, [])(task, llm)

    await run_trials(name, tasks, attempt, recorder, TRIALS)
    return runs


def pick(runs: Sequence[Run], kind: str, size: int) -> list[Run]:
    return [r for r in runs if (r.task.kind, r.task.size) == (kind, size)]


def show_missed(runs: Sequence[Run], charges: dict[str, dict]) -> None:
    """놓친 문제를 정답과 경비 분류로 센다."""
    total, missed, clear = Counter(), Counter(), 0
    for run in runs:
        wrong = run.wrong()
        for one, right in run.task.expect.items():
            key = right, charges[one]["category"]
            total[key] += 1
            missed[key] += one in wrong
            # 판정은 맞았는데 금액 칸을 잘못 적어 코드가 뒤집은 것
            clear += one in wrong and run.said[one]["verdict"] == right
    print(f"  {runs[0].name}: 놓친 문제 {missed.total()}/{total.total()}")
    for (right, category), count in missed.most_common():
        if count:
            rate = f"{count}/{total[right, category]}"
            print(f"    {right}({category}) {rate}")
    print(f"    이 가운데 모델의 판정은 맞았던 것 {clear}")


def show_review(runs: Sequence[Run]) -> None:
    """검토 앞뒤의 기록을 견준다. 조율은 조율 담당의 기록만 보인다."""
    again, right, worse = 0, 0, 0
    for run in runs:
        messages = run.state.messages
        last = max(i for i, m in enumerate(messages) if m.role == "user")
        late = {c.id for m in messages[last:] for c in m.calls}
        now: dict[str, str] = {}
        reread = False
        for call, result in run.state.finished_calls():
            if result.is_error:
                continue
            reread |= call.name == "read_receipts" and call.id in late
            if call.name != "record_findings":
                continue
            for row in call.args["findings"]:
                one, verdict = row["charge_id"], row["verdict"]
                if call.id in late and now.get(one) != verdict:
                    fine = verdict == run.task.expect.get(one, "정상")
                    right, worse = right + fine, worse + (not fine)
                now[one] = verdict
        again += reread
    print(f"  {len(runs)}번 가운데 영수증을 다시 읽은 실행 {again}번, "
          f"판정을 맞게 고침 {right}개, 틀리게 고침 {worse}개")


def show_bundle(runs: Sequence[Run], charges: dict[str, dict]) -> None:
    for name in NAMES:
        tries = [r for r in runs if (r.name, r.task.id) == (name, LOOK)]
        wrong = Counter(one for run in tries for one in run.wrong())
        print(f"  {name}")
        for one, count in sorted(wrong.items()):
            right = tries[0].task.expect.get(one, "정상")
            row = charges[one]
            print(f"    {one} {row['category']}, 정답 {right}: "
                  f"{len(tries)}번 가운데 {count}번 틀림")


def style(run: Run, charges: dict[str, dict]) -> str:
    """항목을 나눈 방식."""
    groups = run.groups()
    if len(groups) == 1:
        return "한 명에게 모두"
    staff = defaultdict(set)
    for n, ids in enumerate(groups):
        for one in ids:
            staff[charges[one]["employee_id"]].add(n)
    if all(len(where) == 1 for where in staff.values()):
        return "같은 직원끼리"
    numbers = [[int(one[-2:]) for one in ids] for ids in groups]
    if all(b - a == 1 for ids in numbers for a, b in zip(ids, ids[1:])):
        return "번호 순서대로"
    return "그 밖"


def show_split(runs: Sequence[Run], charges: dict[str, dict]) -> None:
    workers, sizes = Counter(), Counter()
    styles, twice, left, read = Counter(), 0, 0, 0
    for run in runs:
        groups = run.groups()
        given = [one for ids in groups for one in ids]
        workers[len(groups)] += 1
        sizes.update(len(ids) for ids in groups)
        styles[style(run, charges)] += 1
        twice += len(given) != len(set(given))
        left += len(set(given)) < run.task.size
        seen = {one for call, result in run.state.finished_calls()
                if call.name == "read_receipts" and not result.is_error
                for one in call.args["charge_ids"]}
        read += len(seen) == run.task.size
    for title, counts in (
        ("작업자 수", workers), ("한 명이 맡은 항목 수", sizes),
        ("나눈 방식", styles),
    ):
        found = sorted(counts.items(), key=lambda x: (-x[1], x[0]))
        print(f"  {title}: " + ", ".join(f"{k}: {v}" for k, v in found))
    print(f"  겹쳐 맡긴 실행 {twice}번, 빠뜨린 실행 {left}번\n"
          f"  맡긴 뒤 조율 담당이 영수증을 모두 다시 읽은 실행 {read}번")


def show_lead(runs: Sequence[Run]) -> None:
    """작업자의 기록에서 멈췄을 때와, 조율 담당이 마친 뒤."""
    fixed, broke = 0, 0
    for run in runs:
        before = wrong_items(run.task, run.workers)
        fixed += len(before - run.wrong())
        broke += len(run.wrong() - before)
    first = sum(not wrong_items(run.task, run.workers) for run in runs)
    last = sum(not run.wrong() for run in runs)
    print(f"  모두 맞은 실행: 작업자까지 {first}/{len(runs)}, "
          f"조율 담당이 마친 뒤 {last}/{len(runs)}")
    print(f"  조율 담당이 맞게 고친 항목 {fixed}개, 틀리게 고친 항목 {broke}개")


def show_cost(ids: set[str]) -> None:
    """조율+작업자가 쓴 돈을 맡은 일별로 나눈다."""
    spent: Counter = Counter()
    for line in Path(PATH).read_text(encoding="utf-8").splitlines()[1:]:
        row = json.loads(line)
        name, task_id, who = row["key"].split("/")[:3]
        if name == NAMES[1] and task_id in ids:
            usage = Usage.model_validate(row["reply"]["usage"])
            cost = cost_usd(usage, row["reply"]["model"])
            spent[who.split("-")[0]] += cost
    print(f"  쓴 돈 ${sum(spent.values()):.2f}: " + ", ".join(
        f"{who} {cost / sum(spent.values()):.0%}"
        for who, cost in spent.most_common()
    ))


def show_pairs(runs: Sequence[Run]) -> None:
    """견줄 두 항목을 갈라 맡겼을 때. 모델의 판정과 코드의 판정."""
    total, said, final = Counter(), Counter(), Counter()
    for run in runs:
        for kind, ids in pairs_in(run.task):
            kept = any(ids <= set(group) for group in run.groups())
            key = kind, "한 작업자" if kept else "갈라짐"
            total[key] += 1
            said[key] += all(run.said[i]["verdict"] == kind for i in ids)
            final[key] += all(run.final[i] == kind for i in ids)
    for key in sorted(total):
        print(f"  {', '.join(key)}: 모델 {said[key]}/{total[key]}, "
              f"코드 {final[key]}/{total[key]}")


async def main() -> None:
    tasks = load_tasks("evals/expenses-confirm.jsonl")
    charges = {
        row["charge_id"]: dict(row)
        for row in fresh_db().execute("SELECT * FROM charges")
    }
    with open_recorder(PATH, live=False) as recorder:
        one, many = [await replay(recorder, tasks, name) for name in NAMES]
        print(f"{recorder.model}, {recorder.recorded_on}에 저장한 응답")
    print("\n# 독립 문제, 항목 30개에서 놓친 것(셈은 코드)")
    for runs in (one, many):
        show_missed(pick(runs, "독립", 30), charges)
    print("\n# 하나+검토의 검토가 한 일")
    for size in (6, 30):
        print(f"  항목 {size}개", end="")
        show_review([r for r in one if r.task.size == size])
    print(f"\n# {LOOK}: 두 구성이 모두 실패한 묶음(셈은 코드)")
    show_bundle([*one, *many], charges)
    for size in (6, 30):
        print(f"\n# 조율 담당이 나눈 방식, 항목 {size}개")
        show_split([r for r in many if r.task.size == size], charges)
    print("\n# 조율 담당이 모아 본 효과(셈은 코드)")
    for size in (6, 30):
        print(f"  항목 {size}개")
        show_lead([r for r in many if r.task.size == size])
        show_cost({task.id for task in tasks if task.size == size})
    print("\n# 견줄 두 항목을 맡긴 방식: 두 항목을 모두 바르게 판정한 짝")
    show_pairs([r for r in many if r.task.kind == "이어진"])


if __name__ == "__main__":
    asyncio.run(main())
