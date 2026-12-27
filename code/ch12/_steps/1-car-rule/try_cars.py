"""직접 쓴 배차 규칙에 변경 여덟 개를 넣어 본다. 모델은 쓰지 않는다."""

from mulpure.tasks.car_rule import why_ask

# 설명, 외부 동승자, 열쇠를 가져갔는가, 출발까지 남은 분, 물어야 할 까닭 수
CASES = [
    ("내일 출발", 0, False, 1440, 0),
    ("꼭 120분 남음", 0, False, 120, 0),
    ("119분 남음", 0, False, 119, 1),
    ("이미 출발함", 0, True, -10, 2),
    ("외부 동승자 1명", 1, False, 1440, 1),
    ("열쇠를 가져감", 0, True, 300, 1),
    ("셋 모두 어긋남", 2, True, 30, 3),
    ("바로 지금 출발", 0, False, 0, 1),
]


def main() -> None:
    wrong = 0
    for title, riders, taken, left, expected in CASES:
        reasons = why_ask({
            "outside_riders": riders, "key_taken": taken,
            "minutes_left": left,
        })
        mark = "맞음" if len(reasons) == expected else "다름"
        wrong += mark == "다름"
        answer = ", ".join(reasons) or "스스로 바꿈"
        print(f"[{mark}] {title}: {answer}")
    print(f"{len(CASES)}개 가운데 {len(CASES) - wrong}개 맞음")


if __name__ == "__main__":
    main()
