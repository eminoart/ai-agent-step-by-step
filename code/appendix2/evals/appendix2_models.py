"""같은 과제, 같은 지시문에서 모델만 바꿔 견준다. 2장의 과제 30개."""

import argparse
import asyncio
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from agentkit.evals import (
    Score, Task, cautions, difference, grid, load_tasks, report, run_trials,
    save_scores,
)
from agentkit.recorder import RecordedRun, Recorder, open_recorder
from agentkit.state import RunState
from mulpure.db import fresh_db
from mulpure.tasks.rules import (
    STEPS, answer_rules, opened_rules, read_conclusion
)

# 응답을 찾는 이름. 2장의 응답을 그대로 쓰려고 2장과 같게 둠
RUN_NAME = "확인 순서 지시문"
MARGIN = 0.05  # 이만큼 낮은 것까지는 바꿔도 된다고 미리 정함


@dataclass(frozen=True)
class Config:
    name: str
    trials: int
    at_once: int = 1  # 내 컴퓨터에서는 하나씩

    @property
    def path(self) -> Path:
        safe = self.name.replace(":", "-")
        return Path(f"recordings/appendix2-{safe}.jsonl")


BASE = Config("gemini-3.5-flash-lite", trials=5)
CONFIGS = [
    BASE,
    Config("gpt-6-luna", trials=5, at_once=4),
    Config("qwen3.5:4b", trials=1),
    Config("gemma4:e4b", trials=2),
]


def broken_calls(state: RunState) -> int:
    """모양이 깨져 실행하지 못한 도구 요청. 없는 규정 번호는 세지 않는다."""
    bad = ("없는 도구:", "인자가 맞지 않음.")
    count = sum(
        result.is_error and result.text.startswith(bad)
        for _, result in state.finished_calls()
    )
    last = state.messages[-1]
    # 요청을 답 속에 글로 적음
    count += bool(re.search(
        r"<tool_call|<function=|(search_rules|read_rule|get_employee)\(",
        last.text,
    ))
    return count


async def attempt(
    task: Task, llm: RecordedRun
) -> tuple[RunState, bool, dict[str, bool]]:
    state = await answer_rules(
        task.employee_id, task.question, llm, fresh_db(), STEPS
    )
    value = read_conclusion(state.answer)
    return state, value == task.expect, {
        "깨진 도구 요청": broken_calls(state) > 0,
        "서버 오류": any(
            part.get("type") == "server_error"
            for part in state.messages[-1].raw
        ),
        "결론 줄이 있음": value != "형식 없음",
        "필요한 규정을 엶": set(task.needs) <= opened_rules(state),
    }


def failure_kind(score: Score) -> str:
    """실패 하나에 까닭 하나. 앞의 것부터 본다."""
    if score.checks["서버 오류"]:
        return "모델 서버가 오류를 냄"
    if score.status != "done":
        return f"답 없이 멈춤({score.status})"
    if not score.checks["결론 줄이 있음"]:
        return "결론 줄이 없음"
    if not score.checks["필요한 규정을 엶"]:
        return "필요한 규정을 열지 않음"
    return "규정을 열고도 틀림"


def verdict(low: float, high: float) -> str:
    if low >= -MARGIN:
        return "바꿔도 된다고 볼 근거가 있음"
    if high < 0:
        return "기본 모델보다 낮음"
    return "이 과제로는 가리지 못함"


def show(config: Config, scores: list[Score], base: list[Score]) -> None:
    print("\n" + report(config.name, scores))
    middle = median(score.seconds for score in scores)
    broken = sum(score.checks["깨진 도구 요청"] for score in scores)
    print(f"  모델 대기 중앙값 {middle:.1f}초, 깨진 도구 요청이 나온 실행 "
          f"{broken}번")
    kinds = Counter(failure_kind(s) for s in scores if not s.passed)
    for kind, count in kinds.most_common():
        print(f"  실패: {kind} {count}번")
    if config is not BASE:
        gap, low, high = difference(base, scores)
        print(f"  기본 모델과의 차이 {gap * 100:+.0f}%포인트 (95% 구간 "
              f"{low * 100:+.0f}~{high * 100:+.0f}): {verdict(low, high)}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", metavar="모델", help="이 모델만 새로 부르기")
    args = parser.parse_args()
    tasks = load_tasks("evals/rules.jsonl")
    if args.live:
        [config] = [c for c in CONFIGS[1:] if c.name == args.live]
        with open_recorder(config.path, True, config.name) as recorder:
            await run_trials(
                RUN_NAME, tasks, attempt, recorder,
                config.trials, config.at_once,
            )
        return print(f"{config.path}에 저장함")

    results: dict[str, list[Score]] = {}
    print(f"과제 {len(tasks)}개, 지시문은 모두 같음(2장의 확인 순서)")
    for config in CONFIGS:
        if not config.path.exists():
            print(f"\n{config.name}: 저장한 응답이 없음")
            continue
        with Recorder(config.path, None, "") as recorder:
            scores = await run_trials(
                RUN_NAME, tasks, attempt, recorder, config.trials
            )
        results[config.name] = scores
        show(config, scores, results[BASE.name])
        print(f"  {recorder.recorded_on} 실행")
    save_scores("_output/appendix2-scores.jsonl", results)
    for name, scores in results.items():
        print(f"\n{name}: 과제마다\n{grid(scores)}")
    print(f"\n{cautions(results)}")


if __name__ == "__main__":
    asyncio.run(main())
