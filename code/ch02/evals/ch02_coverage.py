"""95% 구간이 정말 95%인지 모의 실행으로 확인한다. 모델은 안 부른다.

잰 과제별 성공률을 참값으로 놓고, 같은 실험을 여러 번 했다고 치고
구간이 참값을 담은 비율을 센다. ch02_rules.py를 먼저 실행한다.
"""

import json
import random
from pathlib import Path

from agentkit.evals import Score, by_task, interval, mean

SCORES = Path("_output/ch02-scores.jsonl")
TRIALS = 5
ROUNDS = 1500  # 실험을 다시 했다고 치는 횟수


def load_rates() -> dict[str, list[float]]:
    """구성마다 과제별 성공률."""
    results: dict[str, list[Score]] = {}
    for line in SCORES.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        score = Score.model_validate(row)
        results.setdefault(row["config"], []).append(score)
    return {
        name: list(by_task(scores).values())
        for name, scores in results.items()
    }


def one_experiment(rates: list[float], rng: random.Random) -> list[float]:
    """과제를 다시 뽑고, 저마다 다섯 번 실행했다고 친 성공률."""
    tasks = rng.choices(rates, k=len(rates))
    return [
        mean([rng.random() < rate for _ in range(TRIALS)]) for rate in tasks
    ]


def main() -> None:
    if not SCORES.exists():
        raise SystemExit("evals/ch02_rules.py를 먼저 실행하기")
    print(f"과제 30개 x {TRIALS}회를 {ROUNDS:,}번 했다고 칠 때\n")
    for name, rates in load_rates().items():
        truth, rng = mean(rates), random.Random(0)
        covered = above = below = 0
        for _ in range(ROUNDS):
            low, high = interval(one_experiment(rates, rng), rounds=1000)
            covered += low <= truth <= high
            above += truth < low
            below += high < truth
        failed = sum(rate < 1 for rate in rates)
        print(f"{name}: 참값 {truth:.0%}, 실패한 과제 {failed}개")
        print(f"  95% 구간이 참값을 담음 {covered / ROUNDS:.0%}")
        print(f"  구간이 참값보다 높음 {above}번, 낮음 {below}번")


if __name__ == "__main__":
    main()
