"""9장 실험이 함께 쓰는 채점, 보고, 나눌지 정하는 기준."""

import json
from collections.abc import Callable, Sequence
from pathlib import Path

from agentkit.evals import (
    Score, Task, by_task, difference, interval, mean, report,
)
from agentkit.state import RunState
from agentkit.team import Team
from mulpure.db import fresh_db
from mulpure.tasks.expenses import Case, Config, read_findings

# 새로 부르기 전에 정한 값
BASE = "하나+검토"
TRIALS = 5
MAX_TOKENS = {6: 100_000, 30: 400_000}  # 묶음 크기마다 같은 토큰 상한
MARGIN = 0.05       # 성공률이 이만큼까지 낮은 것은 참음
COST_RATIO = 2.0    # 더 정확해도 비용이 이 배를 넘으면 버림
TIME_RATIO = 0.6    # 시간이 목적이면 이 배 안으로 줄어야 함


def attempt_with(
    name: str, config: Config, log: list[dict], match: bool = False
):
    async def attempt(task, llm):
        db = fresh_db()
        team = Team(
            lambda who: llm.recorder.run(f"{llm.name}/{who}", llm.trial),
            MAX_TOKENS[task.size],
        )
        state = await config(team, Case(db, task.id, match))
        # 점수에는 팀 전체가 쓴 양을 적는다
        state.usage, state.model_calls = team.usage, team.model_calls
        llm.seconds = team.seconds
        row = grade(task, read_findings(db, task.id))
        log.append({
            "config": name, "task_id": task.id, "trial": llm.trial,
            "tokens": team.tokens, "agents": team.names, **row,
        })
        passed = not (row["missed"] or row["false_alarms"] or row["blank"])
        return state, passed, {}

    return attempt


def then_code(config: Config, settle: Callable) -> Config:
    """구성이 끝난 뒤, 셈과 비교는 코드의 판정으로 바꾼다."""

    async def run(team: Team, case: Case) -> RunState:
        state = await config(team, case)
        settle(case.db, case.bundle)
        return state

    return run


def grade(task: Task, rows: list[dict]) -> dict:
    """남은 기록을 정답과 견준다. 말로 한 답은 보지 않는다."""
    said = {row["charge_id"]: row["verdict"] for row in rows}
    flagged = {one: v for one, v in said.items() if v != "정상"}
    return {
        "missed": {
            one: said.get(one, "기록 없음")
            for one, right in task.expect.items() if said.get(one) != right
        },
        "false_alarms": {
            one: v for one, v in flagged.items() if one not in task.expect
        },
        "blank": task.size - len(said),
    }


def item_values(
    log: list[dict], tasks: Sequence[Task], name: str
) -> dict[str, list[float]]:
    """묶음마다 문제를 찾은 비율과, 멀쩡한 항목을 문제 삼은 비율."""
    values: dict[str, list[float]] = {"문제를 찾음": [], "헛짚음": []}
    for task in tasks:
        rows = [r for r in log
                if (r["config"], r["task_id"]) == (name, task.id)]
        bad = len(task.expect)
        fine = task.size - bad
        values["문제를 찾음"].append(
            mean([1 - len(r["missed"]) / bad for r in rows]))
        values["헛짚음"].append(
            mean([len(r["false_alarms"]) / fine for r in rows]))
    return values


def item_rates(log: list[dict], tasks: Sequence[Task], name: str) -> str:
    parts = []
    for label, values in item_values(log, tasks, name).items():
        low, high = interval(values)
        parts.append(f"{label} {mean(values):.1%} ({low:.1%}~{high:.1%})")
    return ", ".join(parts)


def item_gaps(
    log: list[dict], tasks: Sequence[Task], base_name: str, name: str
) -> str:
    """같은 묶음끼리 뺀 차이와 구간."""
    base = item_values(log, tasks, base_name)
    other = item_values(log, tasks, name)
    parts = []
    for label in base:
        gaps = [b - a for a, b in zip(base[label], other[label])]
        low, high = interval(gaps)
        parts.append(f"{label} {mean(gaps) * 100:+.1f}%포인트 "
                     f"({low * 100:+.1f}~{high * 100:+.1f})")
    return ", ".join(parts)


def median(values: Sequence[float]) -> float:
    return sorted(values)[len(values) // 2]


def show_config(name, scores, log, tasks) -> None:
    ids = {task.id for task in tasks}
    tokens = [r["tokens"] for r in log
              if r["config"] == name and r["task_id"] in ids]
    mixed = sum(0 < value < 1 for value in by_task(scores).values())
    stopped = sum(score.status != "done" for score in scores)
    print(report(name, scores))
    print(f"  항목: {item_rates(log, tasks, name)}")
    print(f"  시도마다 결과가 달랐던 묶음 {mixed}/{len(tasks)}개")
    print(f"  토큰 중앙값 {median(tokens):,}, 가장 많이 {max(tokens):,}, ", end="")
    print(f"시간 중앙값 {median([s.seconds for s in scores]):.1f}초")
    print(f"  끝까지 가지 못한 실행 {stopped}번")


def wins(base: Sequence[Score], other: Sequence[Score]) -> tuple[int, int]:
    """other가 더 자주 성공한 묶음의 수와, 덜 성공한 묶음의 수."""
    before, after = by_task(base), by_task(other)
    won = sum(after[one] > before[one] for one in before)
    lost = sum(after[one] < before[one] for one in before)
    return won, lost


def head_to_head(base: Sequence[Score], other: Sequence[Score]) -> str:
    """묶음마다 어느 쪽이 더 자주 성공했나. 구간보다 거칠지만 솔직하다."""
    won, lost = wins(base, other)
    same = len(by_task(base)) - won - lost
    return f"나은 묶음 {won}, 못한 묶음 {lost}, 같은 묶음 {same}"


def ratios(base: Sequence[Score], other: Sequence[Score]) -> tuple:
    """비용은 평균끼리, 시간은 중앙값끼리 몇 배인지."""
    cost = mean([s.dollars for s in other]) / mean([s.dollars for s in base])
    time = median([s.seconds for s in other])
    return cost, time / median([s.seconds for s in base])


def compare(base: Sequence[Score], other: Sequence[Score]) -> str:
    gap, low, high = difference(base, other)
    cost, time = ratios(base, other)
    return (
        f"성공률 {gap * 100:+.0f}%포인트 "
        f"({low * 100:+.0f}~{high * 100:+.0f}), "
        f"비용 {cost:.1f}배, 시간 {time:.1f}배"
    )


def decide(base: Sequence[Score], other: Sequence[Score]) -> str:
    """첫 실험의 기준에 맞는지. 새 실험은 ch09_confirm.py가 정한다."""
    _, low, _ = difference(base, other)
    cost, time = ratios(base, other)
    better = low > 0 and cost <= COST_RATIO
    faster = low >= -MARGIN and time <= TIME_RATIO
    return "기준에 맞음" if better or faster else "기준에 안 맞음"


def only(results: dict, tasks: Sequence[Task]) -> dict[str, list[Score]]:
    ids = {task.id for task in tasks}
    return {
        name: [s for s in scores if s.task_id in ids]
        for name, scores in results.items()
    }


def show_group(title, tasks, results, log) -> None:
    print(f"\n## {title}: 묶음 {len(tasks)}개")
    for name, scores in only(results, tasks).items():
        show_config(name, scores, log, tasks)
    show_gaps(tasks, results, log, BASE)


def show_gaps(tasks, results, log, base: str, judge: bool = True) -> None:
    part = only(results, tasks)
    print(f"{base} 기준으로 보면")
    for name, scores in part.items():
        if name != base:
            mark = f" -> {decide(part[base], scores)}" if judge else ""
            print(f"  {name}: {compare(part[base], scores)}{mark}")
            print(f"    {head_to_head(part[base], scores)}")
            print(f"    항목: {item_gaps(log, tasks, base, name)}")


def save_log(path: str, log: list[dict]) -> None:
    """실행마다 놓친 항목과 헛짚은 항목을 남긴다."""
    log.sort(key=lambda r: (r["config"], r["task_id"], r["trial"]))
    Path(path).parent.mkdir(exist_ok=True)
    Path(path).write_text("".join(
        json.dumps(row, ensure_ascii=False) + "\n" for row in log
    ), encoding="utf-8")


def kinds_of(tasks: Sequence[Task]) -> dict[str, list[Task]]:
    groups = {"모두": list(tasks)}
    for task in tasks:
        name = f"{task.kind} 문제, 항목 {task.size}개"
        groups.setdefault(name, []).append(task)
    return groups


def show_all(tasks, results, log) -> None:
    for title, group in kinds_of(tasks).items():
        show_group(title, group, results, log)
