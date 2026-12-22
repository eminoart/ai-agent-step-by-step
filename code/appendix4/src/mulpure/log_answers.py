"""기록 찾기의 답에서 마지막 줄을 읽어 정답과 견준다."""

import re
from datetime import datetime, timedelta

from mulpure.event_log import STORES

NEAR = timedelta(minutes=10)  # 시작 시각은 앞뒤 10분까지 맞은 것으로 봄
NONE, UNKNOWN = "해당 없음", "확인 못 함"


def last_line(answer: str) -> str:
    """마지막 '답: ' 줄. 없으면 빈 글."""
    found = re.findall(r"^[*\s]*답:[*\s]*([^\n]+)", answer, re.MULTILINE)
    return found[-1].strip(" *") if found else ""


def accounts_in(line: str) -> set[str]:
    return set(re.findall(r"u-\d{4}|svc-batch", line))


def is_right(line: str, expect: dict) -> bool:
    """정답에 적힌 것을 모두 맞혀야 성공이다."""
    if "none" in expect:
        zero = expect["none"] == NONE and line == "0건"
        return line == expect["none"] or zero
    if "accounts" in expect:
        return accounts_in(line) == set(expect["accounts"])
    checks = []
    if "stores" in expect:
        named = [store for store in STORES if store in line]
        checks.append(named == expect["stores"])
    if "count" in expect:
        counts = re.findall(r"(\d[\d,]*)건", line)
        checks.append([c.replace(",", "") for c in counts]
                      == [str(expect["count"])])
    if "time" in expect:
        times = re.findall(r"\d\d-\d\d \d\d:\d\d", line)
        near = timedelta(0) if expect.get("exact") else NEAR
        checks.append(
            len(times) == 1
            and abs(moment(times[0]) - moment(expect["time"])) <= near
        )
    return all(checks)


def moment(text: str) -> datetime:
    try:
        return datetime.strptime(f"2026-{text}", "%Y-%m-%d %H:%M")
    except ValueError:  # 없는 시각을 적은 답
        return datetime.min
