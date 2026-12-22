"""직접 써 보기: 사과 쿠폰의 정책."""

from pydantic import BaseModel, ConfigDict, Field

from agentkit.llm import ToolCall
from agentkit.policy import Decision, Policy
from agentkit.state import RunState


class CouponArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: str
    amount: int = Field(gt=0)


def check_coupon(call: ToolCall, state: RunState) -> Decision:
    args = CouponArgs.model_validate(call.args)
    if args.customer_id != state.meta["customer_id"]:
        return Decision("deny", "문의한 고객의 쿠폰이 아님")
    if args.amount > 20_000:
        return Decision("deny", "20,000원을 넘는 쿠폰은 만들 수 없음")
    if args.amount > 5_000:
        return Decision("ask", f"{args.amount:,}원 쿠폰")
    return Decision("allow", "5,000원까지는 바로")


POLICY = Policy(version="연습-1", rules={"issue_coupon": check_coupon})
