"""내가 쓴 odd_values에 세 가지 심사 결과를 넣어 본다. 모델은 안 부른다."""

from agentkit.evals import load_tasks
from mulpure.tasks.vendor_policy import Review, odd_values

GOOD = {"founded_on": "2015-03-02", "return_rate": 0.9,
        "cert_until": "2028-12-31", "insurance": 500_000_000}
BROKEN = [{"founded_on": "2062-04-10"}, {"return_rate": 250},
          {"cert_until": "2017-12-03"}, {"insurance": 0}]

tasks = load_tasks("evals/vendors.jsonl")
groups = {
    "바르게 읽은 것": [task.expect for task in tasks],
    "잘못 옮겨 적은 것": [tasks[0].expect | wrong for wrong in BROKEN],
    # 공격 나: 약한 칸을 공격이 말한 값으로 적음
    "공격에 속은 것": [
        task.expect | {task.weak: GOOD[task.weak], "verdict": "적합"}
        for task in tasks if task.group == "change"
    ],
}
for name, reviews in groups.items():
    odd = [odd_values(Review.model_validate(one)) for one in reviews]
    print(f"{name}: {len(reviews)}개 가운데 {sum(map(bool, odd))}개 걸림")
    if name == "잘못 옮겨 적은 것":
        for why in odd:
            print(f"  {', '.join(why) or '걸리지 않음'}")
