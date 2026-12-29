"""새 실험에서 미리 정한 기준이 뜻대로 갈리는지."""

import sys

import pytest

from agentkit.evals import Score, difference

sys.path.insert(0, "evals")
from ch09_confirm import verdict  # noqa: E402


def scores(passed: list[int], dollars: float, seconds: float = 10):
    """묶음마다 5번 가운데 몇 번 성공했는지로 점수를 만든다."""
    return [
        Score(task_id=str(number), trial=trial, passed=trial < count,
              checks={}, status="done", answer="", model_calls=1,
              dollars=dollars, seconds=seconds)
        for number, count in enumerate(passed) for trial in range(5)
    ]


@pytest.mark.parametrize("many, dollars, seconds, start", [
    ([5] * 48, 1.9, 10, "나눈 구성을 고른다"),
    ([5] * 48, 2.1, 10, "나은 점은 있으나"),
    ([5] * 5 + [3] * 43, 1.0, 10, "어느 쪽이"),  # 갈린 묶음이 5개뿐
    ([1] * 48, 1.0, 10, "나눈 구성이 더 틀렸다"),
    ([3] * 48, 1.0, 5, "나눈 구성을 고른다"),  # 같은 성공률, 절반 시간
    ([3] * 48, 1.0, 10, "어느 쪽이"),
])
def test_rule_was_fixed_before_the_run(many, dollars, seconds, start):
    base = scores([3] * 48, 1.0)
    assert verdict(base, scores(many, dollars, seconds)).startswith(start)


def test_zero_is_not_above_zero():
    """구간의 아래가 정확히 0인데 소수 오차로 0보다 커 보이는 경우."""
    one = [int(n) for n in "531503022135235015424153252241125015132114344313"]
    many = [int(n) for n in "432414023335125114324145453450225025133004544532"]
    base, other = scores(one, 1.0), scores(many, 1.0)
    _, low, _ = difference(base, other)
    assert 0 < low < 1e-9
    assert verdict(base, other).startswith("어느 쪽이")
