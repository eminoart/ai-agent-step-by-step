"""직접 써 보기: 업무에 맞는 모델 고르기."""

INSIDE = {"사내 모델"}


def my_choose(inside_only: bool, passed: list, alive: set) -> str:
    """통과했고, 보내도 되고, 켜져 있는 첫 모델. 없으면 '사람에게'."""
    for name in passed:
        if inside_only and name not in INSIDE:
            continue
        if name in alive:
            return name
    return "사람에게"
