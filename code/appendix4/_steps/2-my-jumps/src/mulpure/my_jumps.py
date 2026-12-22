"""직접 써 보기: 갑자기 늘어난 때 찾기."""


def my_jumps(counts: dict[str, int], least: int = 5) -> list[str]:
    """10분 묶음에서 least건 이상으로 처음 올라선 시각들."""
    found, high = [], False
    for at, count in counts.items():
        if count >= least and not high:
            found.append(at)
        high = count >= least
    return found
