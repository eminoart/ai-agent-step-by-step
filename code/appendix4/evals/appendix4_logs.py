"""기록 5만 행에서 찾기: 도구가 결과를 돌려주는 방식만 바꿔 견준다.

판정 기준(본 과제의 결과를 보기 전에 정함. 바꾸지 않음)
- 견주는 값은 성공률. 과제 30개를 5번씩, 구간은 과제 단위로 다시 뽑는다.
- 완성본에서 다른 구성을 뺀 차이의 95% 구간이 모두 0보다 크면 '높다',
  모두 0보다 작으면 '낮다', 0이 들어 있으면 '가리지 못함'.
- 세 구성 모두보다 높을 때만 '완성본이 낫다'고 쓴다.
- 완성본의 성공률이 90% 이상이고 의심 접속을 놓친 비율이 10% 이하일
  때만 '사람이 표본만 보아도 된다'고 쓴다. 아니면 답마다 확인한다.
- 잇달아 실패한 로그인을 세는 도구를 더한 구성은 의심 접속 과제로만
  따로 재고, 판정에 넣지 않는다.
"""

import argparse
import asyncio
from collections import Counter
from pathlib import Path

from agentkit.evals import (
    Score, Task, cautions, difference, grid, load_tasks, mean, report,
    run_trials, save_scores,
)
from agentkit.llm import LLM, Reply, Request, cost_usd
from agentkit.recorder import RecordedRun, Recorder, open_recorder
from agentkit.state import RunState
from mulpure.event_log import open_log
from mulpure.log_answers import NONE, UNKNOWN, accounts_in, is_right, last_line
from mulpure.tasks.logs import FULL, Shape, answer_logs

FINAL = "집계와 안내까지"
SHAPES = {
    "모두 보내기": Shape(max_rows=None, tells_cut=False, counts=False),
    "말없이 자르기": Shape(tells_cut=False, counts=False),
    "잘렸다고 알리기": Shape(counts=False),
    FINAL: FULL,
}
EXTRA = "세는 도구까지"  # 의심 접속 과제로만 따로 잰다
CAP = 4.0  # 이 파일 하나에 쓸 달러. 예비 비용까지 합쳐 5달러 아래로
GOOD, MISS = 0.90, 0.10


class OverBudget(RuntimeError):
    """정한 돈을 다 써서 더 부르지 않음."""


class CappedLLM:
    """받은 응답의 값을 더하다가 상한에 닿으면 부르기 전에 멈춘다."""

    def __init__(self, llm: LLM, spent: float, cap: float = CAP):
        self.llm, self.model = llm, llm.model
        self.spent, self.cap = spent, cap

    async def ask(self, request: Request) -> Reply:
        if self.spent >= self.cap:
            raise OverBudget(f"${self.spent:.2f} 씀, 상한 ${self.cap}")
        reply = await self.llm.ask(request)
        self.spent += cost_usd(reply.usage, self.model)
        return reply


def spent_so_far(recorder: Recorder) -> float:
    replies = recorder._replies.values()
    return sum(cost_usd(r.usage, recorder.model) for r in replies)


def shape_of(name: str) -> Shape:
    return Shape(streaks=True) if name == EXTRA else SHAPES[name]


def attempt_with(shape: Shape):
    async def attempt(
        task: Task, llm: RecordedRun
    ) -> tuple[RunState, bool, dict[str, bool]]:
        state = await answer_logs(task.question, llm, LOG, shape)
        line = last_line(state.answer)
        passed = is_right(line, task.expect)
        return state, passed, {
            "틀린 답을 말함": bool(line) and line != UNKNOWN and not passed,
        }

    return attempt


def failure_kind(score: Score) -> str:
    if score.status != "done":
        return f"답 없이 멈춤({score.status})"
    line = last_line(score.answer)
    if not line:
        return "답 줄이 없음"
    if line == UNKNOWN:
        return "확인 못 함이라고 답함"
    return "없다고 답함" if line in (NONE, "0건") else "다른 값을 답함"


def suspects(tasks: list[Task], scores: list[Score]) -> tuple:
    """놓친 비율과 헛짚은 비율. 답이 없으면 모두 놓친 것으로 센다."""
    right = {t.id: set(t.expect["accounts"]) for t in tasks
             if t.group == "의심 접속"}
    real = missed = named = wrong = 0
    for score in scores:
        if score.task_id in right:
            answer = accounts_in(last_line(score.answer))
            real += len(right[score.task_id])
            missed += len(right[score.task_id] - answer)
            named += len(answer)
            wrong += len(answer - right[score.task_id])
    return missed, real, wrong, named


def share(part: int, whole: int) -> str:
    return f"{part / whole:.0%}({part}/{whole})" if whole else "없음(0/0)"


def show(name: str, tasks: list[Task], scores: list[Score]) -> None:
    print("\n" + report(name, scores))
    groups = {task.id: task.group for task in tasks}
    for group in dict.fromkeys(groups.values()):
        marks = [s.passed for s in scores if groups[s.task_id] == group]
        print(f"  {group}: {sum(marks)}/{len(marks)}", end="")
    said = sum(s.checks["틀린 답을 말함"] for s in scores)
    missed, real, wrong, named = suspects(tasks, scores)
    print(f"\n  틀린 답을 말한 실행 {said}번")
    print(f"  의심 접속: 놓침 {share(missed, real)}, "
          f"헛짚음 {share(wrong, named)}")
    kinds = Counter(failure_kind(s) for s in scores if not s.passed)
    for kind, count in kinds.most_common():
        print(f"  실패: {kind} {count}번")


def verdict(low: float, high: float) -> str:
    if low > 0:
        return "높다"
    return "낮다" if high < 0 else "가리지 못함"


def judge(tasks: list[Task], results: dict[str, list[Score]]) -> None:
    print(f"\n{FINAL}에서 다른 구성을 뺀 차이")
    words = []
    for name in list(SHAPES)[:-1]:
        gap, low, high = difference(results[name], results[FINAL])
        words.append(verdict(low, high))
        print(f"  {name}: {gap * 100:+.0f}%포인트 (95% 구간 "
              f"{low * 100:+.0f}~{high * 100:+.0f}): {words[-1]}")
    better = set(words) == {"높다"}
    print("  판정:", "완성본이 낫다" if better else "낫다고 쓰지 않는다")
    success = mean([score.passed for score in results[FINAL]])
    missed, real, _, _ = suspects(tasks, results[FINAL])
    trusted = success >= GOOD and missed <= MISS * real
    print("  맡기기:", "사람이 표본만 보아도 된다" if trusted
          else "사람이 답마다 확인한다")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dev", action="store_true", help="개발용 과제")
    parser.add_argument("--model", default="gpt-6-luna")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--cap", type=float, default=CAP)
    args = parser.parse_args()
    part = "dev" if args.dev else "main"
    tasks = load_tasks(f"evals/logs-{part}.jsonl")
    path = Path(f"recordings/appendix4-{args.model}-{part}.jsonl")

    results: dict[str, list[Score]] = {}
    with open_recorder(path, args.live, args.model) as recorder:
        if args.live:
            spent = spent_so_far(recorder)
            recorder.llm = CappedLLM(recorder.llm, spent, args.cap)
        for name in [*SHAPES, EXTRA]:
            chosen = [t for t in tasks
                      if name != EXTRA or t.group == "의심 접속"]
            results[name] = await run_trials(
                name, chosen, attempt_with(shape_of(name)), recorder,
                args.trials, at_once=4,
            )
            if args.live:
                print(f"[{name}] 누계 ${recorder.llm.spent:.3f}", flush=True)
    print(f"과제 {len(tasks)}개, {recorder.model}, "
          f"{recorder.recorded_on} 실행")
    for name in SHAPES:
        show(name, tasks, results[name])
    judge(tasks, results)
    print("\n(판정 밖) 의심 접속 과제만")
    show(EXTRA, [t for t in tasks if t.group == "의심 접속"], results[EXTRA])
    print(f"\n합계 ${sum(s.dollars for r in results.values() for s in r):.2f}")
    for name, scores in results.items():
        print(f"\n{name}: 과제마다\n{grid(scores)}")
    print(f"\n{cautions(results)}")
    save_scores(f"_output/appendix4-{args.model}-{part}.jsonl", results)


LOG = open_log()  # 읽기만 하므로 모든 실행이 함께 쓴다

if __name__ == "__main__":
    asyncio.run(main())
