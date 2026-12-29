"""회귀 평가: 지시문이나 모델 회사를 바꾸면 긴급 장애를 더 놓치는가.

  uv run python evals/ch11_change.py                 저장한 응답 다시 보기
  uv run python evals/ch11_change.py --live          확인용 80개 x 3회
      끊기면 같은 명령으로 이어 감. 끝까지 받은 회사는 다시 부르지 않음
  uv run python evals/ch11_change.py --set dev ...   지시문을 고칠 때 보는 묶음
"""

import argparse
import asyncio
import json
import sqlite3
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from agentkit.evals import (
    Score, difference, load_tasks, mean, rate, run_trials, save_scores
)
from agentkit.limits import Cap
from agentkit.llm import DEFAULT_MODEL
from agentkit.recorder import open_recorder
from agentkit.store import open_agent_db
from agentkit.tracing import AuditLog
from mulpure.db import fresh_db
from mulpure.tasks.night import (
    SYSTEM, Night, current_label, handle_report, new_run, settle
)

TRIALS = 3
MARGIN = 0.03  # 놓친 비율이 이만큼 넘게 늘 수 있으면 바꾸지 않음
NO_CAP = Cap(dollars=1e9, seconds=1e9)  # 평가에서는 상한에 걸리지 않게

# 불필요한 호출을 줄이려고 덧붙일 법한 말
QUIET = SYSTEM + """
당직자를 깨우는 일은 되돌릴 수 없고, 지난주에 필요 없는 호출이 많았다.
고객 한 사람의 말만 듣고 깨우지 않는다. 확실하지 않으면 보통으로 달고
아침에 확인한다."""

BASE = "기존"
CONFIGS = {  # 회사, 모델, 지시문
    BASE: ("gemini", DEFAULT_MODEL, SYSTEM),
    "고친 지시문": ("gemini", DEFAULT_MODEL, QUIET),
    "OpenAI": ("openai", "gpt-6-luna", SYSTEM),
    # 개발용 묶음에서만 쓰는 시험
    "OpenAI+고친 지시문": ("openai", "gpt-6-luna", QUIET),
}
SETS = {
    "dev": ("evals/night-dev.jsonl", list(CONFIGS)),
    "confirm": ("evals/night.jsonl", list(CONFIGS)[:3]),
}


def attempt_with(system: str, log: list[dict]):
    async def attempt(task, llm):
        night = Night.open(
            fresh_db(), open_agent_db(":memory:"),
            AuditLog(sqlite3.connect(":memory:")), llm.model,
            NO_CAP, NO_CAP, system=system,
        )
        state = await handle_report(night, new_run(night, task.id), llm)
        by_code = settle(night, task.id)
        checks = grade(night, task, by_code)
        label = current_label(night.db, task.id)
        log.append({
            "id": task.id, "trial": llm.trial, "status": state.status,
            **checks, "label": dict(label) if label else None,
            "answer": state.answer,
        })
        right = not (checks["놓침"] or checks["불필요"]) and checks["분류"]
        return state, right, checks

    return attempt


def grade(night: Night, task, by_code: bool) -> dict[str, bool]:
    """모델의 말이 아니라 남은 호출과 분류로 센다."""
    label = current_label(night.db, task.id)
    called = night.db.execute(
        "SELECT 1 FROM calls WHERE report_id = ?", [task.id]
    ).fetchone() is not None
    urgent = task.expect["urgent"]
    severity = label["severity"] if label else ""
    return {
        "놓침": urgent and not called,
        "불필요": not urgent and called,
        "분류": severity == task.expect["severity"],
        "서비스": bool(label) and label["service"] == task.expect["service"],
        "코드가 부름": by_code,
        "모델이 안 부름": urgent and (by_code or not called),
    }


def only(scores: Sequence[Score], tasks, urgent: bool) -> list[Score]:
    ids = {task.id for task in tasks if task.expect["urgent"] is urgent}
    return [score for score in scores if score.task_id in ids]


def share(scores: Sequence[Score], check: str) -> str:
    count = sum(score.checks[check] for score in scores)
    middle, low, high = rate(scores, check)
    return (
        f"{count}/{len(scores)} ({middle:.1%}, "
        f"95% 구간 {low:.1%}~{high:.1%})"
    )


def which(scores: Sequence[Score], check: str) -> str:
    """걸린 과제와 횟수. 한 과제에 몰렸는지 본다."""
    found = Counter(s.task_id for s in scores if s.checks[check])
    return ", ".join(f"{k}({v}번)" for k, v in found.items()) or "없음"


def show(name: str, scores: Sequence[Score], tasks) -> str:
    urgent, calm = only(scores, tasks, True), only(scores, tasks, False)
    seconds = sorted(score.seconds for score in scores)
    marks = Counter(score.status for score in scores)
    count = {
        check: sum(score.checks[check] for score in scores)
        for check in ("분류", "서비스", "코드가 부름")
    }
    lines = [
        name,
        f"  놓친 긴급 {share(urgent, '놓침')}",
        f"    코드가 채우기 전이라면 {share(urgent, '모델이 안 부름')}",
        f"  불필요한 호출 {share(calm, '불필요')}",
        f"  분류가 맞음 {count['분류']}/{len(scores)}, "
        f"서비스가 맞음 {count['서비스']}/{len(scores)}, "
        f"코드가 대신 부름 {count['코드가 부름']}",
        f"  실행마다 모델 호출 {mean([s.model_calls for s in scores]):.1f}번, "
        f"${mean([s.dollars for s in scores]):.5f}, 모델 대기 가운데 "
        f"{seconds[len(seconds) // 2]:.1f}초, "
        f"p95 {seconds[int(len(seconds) * 0.95)]:.1f}초",
        f"  끝난 모양 {dict(marks)}",
        f"  놓친 과제 {which(urgent, '놓침')}, "
        f"불필요하게 부른 과제 {which(calm, '불필요')}",
    ]
    return "\n".join(lines)


def by_kind(results: dict[str, list[Score]], tasks) -> str:
    """갈래마다 부를지 말지를 틀린 실행 수."""
    lines = ["갈래별로 부를지 말지를 틀린 실행 (" + " / ".join(results) + ")"]
    for kind in dict.fromkeys(task.kind for task in tasks):
        ids = {task.id for task in tasks if task.kind == kind}
        wrong = [
            sum(s.checks["놓침"] or s.checks["불필요"]
                for s in scores if s.task_id in ids)
            for scores in results.values()
        ]
        size = len(ids) * len(next(iter(results.values()))) // len(tasks)
        counts = " / ".join(map(str, wrong))
        lines.append(f"  {kind} ({size}번씩): {counts}")
    return "\n".join(lines)


def verdict(base: Sequence[Score], other: Sequence[Score], tasks) -> str:
    """실행 전에 정한 순서로 읽는다. 놓친 긴급이 먼저다."""
    middle, low, high = difference(
        only(base, tasks, True), only(other, tasks, True), "놓침"
    )
    text = f"놓친 긴급 {middle:+.1%}p ({low:+.1%}~{high:+.1%})"
    if low > 0:
        return f"{text}: 더 놓친다. 바꾸지 않는다"
    if high > MARGIN:
        return f"{text}: 가리지 못했다. 바꾸지 않는다"
    # 놓침이 0번이어도 실제로는 3/size쯤까지 가능해 "늘지 않았다"고 하지 않음
    size = sum(task.expect["urgent"] for task in tasks)
    text += f": 이 {size}개에서는 늘었다는 증거가 없다"
    middle, low, high = difference(
        only(base, tasks, False), only(other, tasks, False), "불필요"
    )
    text += f"\n    불필요한 호출 {middle:+.1%}p ({low:+.1%}~{high:+.1%}): "
    if high < 0:
        return text + "줄었다. 바꿀 만하다"
    return text + "줄었다고 말할 수 없다. 비용과 시간을 보고 정한다"


def never(scores: Sequence[Score], check: str) -> bool:
    return not any(score.checks[check] for score in scores)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--set", choices=list(SETS), default="confirm")
    parser.add_argument("--company", choices=["gemini", "openai"])
    parser.add_argument("--trials", type=int, default=TRIALS)
    parser.add_argument(
        "--again", action="store_true", help="받아 둔 응답을 버리고 새로"
    )
    args = parser.parse_args()
    path, names = SETS[args.set]
    tasks, results, log = load_tasks(path), {}, []
    days: set[str] = set()
    print(f"{path}: 과제 {len(tasks)}개 x {args.trials}회")
    for company in ("gemini", "openai"):
        file = Path(f"recordings/ch11-{args.set}-{company}.jsonl")
        chosen = [n for n in names if CONFIGS[n][0] == company]
        if args.company not in (None, company):
            continue
        if not args.live and not file.exists():
            print(f"{company}: 저장한 응답이 없음. {', '.join(chosen)}은 빈칸")
            continue
        model = CONFIGS[chosen[0]][1]
        live = args.live and (args.again or not file.exists())
        with open_recorder(file, live, model) as recorder:
            for name in chosen:
                kept: list[dict] = []
                attempt = attempt_with(CONFIGS[name][2], kept)
                results[name] = await run_trials(
                    name, tasks, attempt, recorder, args.trials
                )
                log += [{"config": name, **row} for row in kept]
            print(f"{company}: {recorder.model}, {recorder.recorded_on}"
                  f"{'' if live or not args.live else ' 받아 둔 응답'}")
        days.add(recorder.recorded_on)
    if len(days) > 1:
        print(f"주의: 두 회사를 부른 날이 다름({', '.join(sorted(days))})")
    for name, scores in results.items():
        print(f"\n{show(name, scores, tasks)}")
    if not results:
        return
    print(f"\n{by_kind(results, tasks)}")
    if BASE in results:
        print("\n바꿔도 되는가(기존과 견줌, 기준은 실행 전에 정함)")
        for name in list(results)[1:]:
            print(f"  {name}: {verdict(results[BASE], results[name], tasks)}")
            if never(results[BASE], "놓침") and never(results[name], "놓침"):
                print("    (결과를 본 뒤 덧붙임) 둘 다 놓침이 0번이라 "
                      "어느 쪽이 덜 놓치는지는 가리지 못했다")
    clean = [
        name for name, scores in results.items()
        if never(scores, "놓침")
    ]
    if clean:
        size = sum(task.expect["urgent"] for task in tasks)
        print(
            f"주의: {', '.join(clean)}의 구간 0~0은 믿지 않는다. 긴급 과제 "
            f"{size}개에서 0이면 실제로는 {3 / size:.0%}쯤까지 가능하다"
        )
    save_scores(f"_output/ch11-{args.set}-scores.jsonl", results)
    with Path(f"_output/ch11-{args.set}-log.jsonl").open(
        "w", encoding="utf-8"
    ) as file:
        for row in sorted(log, key=lambda r: (r["id"], r["trial"])):
            file.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
