"""직접 쓴 함수에 여섯 가지 경우를 넣어 본다. 모델은 부르지 않는다."""

from mulpure.my_choose import my_choose

BOTH = ["사내 모델", "싼 모델"]
CASES = {
    "공개 자료, 둘 다 켜짐": (False, BOTH, {"사내 모델", "싼 모델"}),
    "공개 자료, 사내 모델 꺼짐": (False, BOTH, {"싼 모델"}),
    "고객 정보, 둘 다 켜짐": (True, BOTH, {"사내 모델", "싼 모델"}),
    "고객 정보, 사내 모델 꺼짐": (True, BOTH, {"싼 모델"}),
    "고객 정보, 싼 모델만 통과": (True, ["싼 모델"], {"사내 모델", "싼 모델"}),
    "공개 자료, 통과한 모델 없음": (False, [], {"사내 모델", "싼 모델"}),
}

for name, case in CASES.items():
    print(f"{name}: {my_choose(*case)}")
