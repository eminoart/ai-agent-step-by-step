"""실패한 답을 읽고 다시 센다. 결과를 본 뒤 더한 것이라 판정에는 안 쓴다.

appendix2_read.json은 설명은 맞는데 결론 줄만 채점기와 다른 답의 목록이다.
appendix2_models.py를 먼저 실행한다.
"""

import json
from pathlib import Path

from agentkit.evals import Score, difference, rate

SCORES = Path("_output/appendix2-scores.jsonl")
READ = Path("evals/appendix2_read.json")


def main() -> None:
    right = json.loads(READ.read_text(encoding="utf-8"))
    results: dict[str, list[Score]] = {}
    for line in SCORES.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        score = Score.model_validate(row)
        if f"{score.task_id}#{score.trial}" in right[row["config"]]:
            score.passed = True
        results.setdefault(row["config"], []).append(score)
    base, *_ = results.values()
    print("설명이 맞으면 결론 줄이 달라도 맞다고 칠 때")
    for name, scores in results.items():
        middle, low, high = rate(scores)
        gap, below, above = difference(base, scores)
        print(f"  {name}: {middle:.0%} ({len(scores)}번 중 "
              f"{sum(s.passed for s in scores)}번, {low:.0%}~{high:.0%}), "
              f"차이 {gap * 100:+.0f}%포인트 "
              f"({below * 100:+.0f}~{above * 100:+.0f})")


if __name__ == "__main__":
    main()
