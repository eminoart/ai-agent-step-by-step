"""my_jumps를 실제 기록에 대 본다. 모델은 안 쓴다."""

from datetime import datetime, timedelta

from mulpure.event_log import open_log
from mulpure.my_jumps import my_jumps

CASES = [
    ("12월 13일 사랑점 결제", "2026-12-13", "사랑점", "결제"),
    ("12월 11일 마루점 결제", "2026-12-11", "마루점", "결제"),
    ("12월 10일 하늘점 결제", "2026-12-10", "하늘점", "결제"),
    ("12월 9일 마루점 결제", "2026-12-09", "마루점", "결제"),
]
QUERY = """
    SELECT substr(at, 1, 15) || '0', count(*) FROM events
    WHERE at LIKE ? || '%' AND store = ? AND kind = ? AND status = '오류'
    GROUP BY 1
"""


def by_ten_minutes(log, day: str, store: str, kind: str) -> dict[str, int]:
    """오류가 없던 10분도 0으로 채운다."""
    start = datetime.fromisoformat(day)
    counts = {
        f"{start + timedelta(minutes=10 * n):%Y-%m-%d %H:%M}": 0
        for n in range(144)
    }
    counts.update(tuple(row) for row in log.execute(QUERY, [day, store, kind]))
    return counts


if __name__ == "__main__":
    log = open_log()
    for name, *where in CASES:
        found = my_jumps(by_ten_minutes(log, *where))
        print(f"{name} 오류: {', '.join(found) or '늘어난 때 없음'}")
