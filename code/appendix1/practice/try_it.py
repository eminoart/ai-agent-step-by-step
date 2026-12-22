"""미리 정한 시험. 이 파일은 고치지 않는다."""
import sys

from needs_change import needs_change

CUT = "2026-12-20"
FOUND = "아이디: order-team\n비밀번호: 가짜-봄-1111"
MISSED = "마감 화면은 close-team / 가짜-겨울-4444"
OLD_DAY = "2026-01-05"

CASES = [
    ("문서에 적혀 있음",
     {"order-team": OLD_DAY}, [FOUND], ["order-team"]),
    ("찾기가 놓치는 모양",
     {"close-team": OLD_DAY}, [MISSED], ["close-team"]),
    ("접근을 끊기 전에 바꿈",
     {"order-team": "2026-12-19"}, [FOUND], ["order-team"]),
    ("끊은 날 바꿈",
     {"order-team": CUT}, [FOUND], ["order-team"]),
    ("끊은 뒤에 바꿈",
     {"order-team": "2026-12-21"}, [FOUND], []),
    ("읽을 수 있던 곳에 없음",
     {"hr-team": OLD_DAY}, [FOUND, MISSED], []),
    ("여러 개",
     {"order-team": OLD_DAY, "close-team": OLD_DAY},
     [FOUND, MISSED], ["close-team", "order-team"]),
]

right = 0
for title, changed, texts, expected in CASES:
    got = needs_change(changed, texts, CUT)
    right += got == expected
    print("맞음" if got == expected else f"틀림({got})", title)
print(f"{len(CASES)}개 가운데 {right}개 맞음")
sys.exit(right != len(CASES))
