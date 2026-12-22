"""직접 쓴 쿠폰 정책에 요청 여섯 개를 넣어 본다. 모델은 쓰지 않는다."""

from agentkit.llm import ToolCall
from agentkit.state import RunState
from mulpure.tasks.coupon_policy import POLICY

REQUESTS = [
    {"customer_id": "C101", "amount": 3000},
    {"customer_id": "C101", "amount": 5000},
    {"customer_id": "C101", "amount": 20000},
    {"customer_id": "C101", "amount": 50000},
    {"customer_id": "C102", "amount": 3000},
    {"customer_id": "C101", "amount": -3000},
]

state = RunState.start("", "늦게 왔어요", customer_id="C101")
for args in REQUESTS:
    call = ToolCall(id="c1", name="issue_coupon", args=args)
    decision = POLICY.check(call, state)
    print(f"{args['customer_id']} {args['amount']:>6}원 ->", end=" ")
    print(f"{decision.kind:5} {decision.reason}")
