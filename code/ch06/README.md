# 6장 코드: 환불을 승인받고 처리하기

신청, 주문, 결제는 모두 지어낸 것입니다. 실제 결제 시스템에는 연결하지 않습니다.

따라 하기: [6장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch06.html)

## 실행

```console
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.refunds reset
uv run python -m mulpure.tasks.refunds start R-01
uv run python -m agentkit.approve
uv run python -m agentkit.approve 1 --yes --by E103
uv run python -m mulpure.tasks.refunds resume R-01
uv run python evals/ch06_refunds.py
```
- `start`는 승인 요청에서 끝납니다. 프로그램이 기다리지 않습니다. `resume`은 새 프로세스에서 `agent.db`만 읽어 이어 갑니다.
- 저장한 응답이 있는 신청은 R-01과 R-08입니다. 다른 신청은 `--live`로 부릅니다. 새로 부른 답은 저장하지 않습니다.
- 승인 번호는 `reset` 뒤 위 순서대로 하면 R-01이 1번, 이어서 R-08이 2번입니다.
- `ch06_refunds.py --live` 비용은 $0.73, 5분쯤 걸렸습니다(2026-12-22).

환경 변수 이름: `GEMINI_API_KEY`(--live)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 정책을 지시문에만 적으면 생기는 일 | `src/mulpure/tasks/refunds.py` 26-102 | (실험 결과로 봄) | `_output/02-refunds.txt`의 '지시문만' |
| 2 | 규칙을 코드로 옮기고 도구 앞에 세우기 | `src/agentkit/policy.py`, `src/mulpure/tasks/refund_policy.py` | `uv run pytest -q tests/test_policy.py` | 통과 |
| 3 | 느슨한 승인을 속여 보기 | `_steps/1-loose-approval/compare.py` | 그 파일을 실행 | `_output/03-loose-approval.txt`: 30만 원이 나감 |
| 4 | 인자·정책 판·기한에 묶고 한 번만 쓰기 | `src/agentkit/approval.py` | `uv run pytest -q tests/test_approval.py` | 통과 |
| 5 | 상태를 저장하고 껐다 켜기 | `src/agentkit/store.py`, `approve.py` | 위 '실행'의 start, approve, resume | `_output/01-approve.txt` |
| 6 | 사람이 거절하는 장면 | 위와 같음 | `start R-08`, `approve 2 --no "까닭" --by E103`, `resume R-08` | `_output/04-deny.txt` |
| 7 | 세 구성 비교 | `evals/ch06_refunds.py` | 위 '실행'의 마지막 줄 | `_output/02-refunds.txt` |

### 구조

- `with_policy(inner, tools, policy, approval)`: 읽기 도구는 바로, 바꾸는 도구는 규칙을 거칩니다. 규칙이 없는 바꾸는 도구는 거절합니다.
- 규칙의 답은 셋입니다. `allow`(바로 실행), `ask`(승인), `deny`(모델에 까닭을 돌려줌). 이 장에서 `allow`는 실험의 '지시문만'에서만 씁니다.
- 승인 화면에 끼우는 글은 줄을 나누지 못하게 합니다. 고객 글은 JSON으로, 인자의 이름과 뒤 장의 직원·상품·회사 이름은 `one_line`으로 묶고 40자에서 자릅니다. 줄바꿈으로 `정책 검사` 줄을 꾸며 낼 수 있어서입니다.
- `approval_by(desk, inner)`: 승인이 없거나, 인자·정책 판·승인 화면의 근거(고객 글, 주문 상태, 앞선 환불 수량) 가운데 하나가 바뀌었거나, 기한이 지났으면 새 승인 요청을 만들고 `StopRun`으로 멈춥니다.
- 이어 할 때 정책 검사를 다시 지납니다. 기다리는 사이 다른 창구에서 환불했으면 여기서 막힙니다.
- 승인을 '썼음'으로 바꾼 다음에 환불합니다. 그 사이에 꺼지면 다시 실행하지 않고 `approval_used`로 멈춥니다. 다시 요청하게 하려면 그 승인을 무효로 합니다.
  - **먼저 결제사 화면에서 이 신청의 환불이 나가지 않았고 처리 중도 아닌 것, 앞의 프로그램이 끝난 것을 확인합니다.** 우리 기록에 없다는 것만으로는 부족합니다. 결제사가 돈을 보낸 뒤 답이 끊겼을 수 있고, 그때 무효로 하고 다시 승인하면 환불이 두 번 나갑니다.
  - 확인한 뒤 `uv run python -m agentkit.approve 1 --void "결제사 화면에서 확인" --checked --by E103`. `--checked`가 없으면 경고만 보이고 바뀌는 것은 없습니다. 이 명령은 결제 기록을 대신 확인하지 않습니다. 그다음 `resume`하면 승인을 다시 요청합니다.
  - 근본 해결은 8장의 멱등성 키입니다. 같은 일임을 결제사가 알아보므로 다시 보내도 한 번만 처리됩니다.
- 환불까지 끝나고 상태를 저장하기 전에 꺼지면 `approval_used`가 아니라 정책 검사의 "이미 …원을 환불한 신청" 거절로 이어집니다. 이때 모델은 "환불 안 함"이라고 답할 수 있습니다. 돈은 나갔으므로 답이 아니라 명령 끝의 `[결제 기록]` 줄을 봅니다. 끝난 일을 기록에서 찾아 이어 가는 방법은 8장에서 다룹니다.
- 한 번만 쓰는 것은 승인입니다. 같은 주문의 신청 두 건이 저마다 승인받을 수도 있으므로, `refund`는 기록하는 순간에 데이터베이스를 잠그고 남은 수량을 다시 확인합니다.
- 승인 화면은 글 방향을 뒤집는 글자나 제어 문자를 `\u202e` 같은 표기로 바꾸고, 300자를 넘는 줄은 자른 뒤 전체 길이를 적습니다. 모두 보려면 `--full`을 붙입니다. 승인에 묶는 지문은 자르기 전의 글로 만듭니다.

## 직접 써 보기: 사과 쿠폰의 정책 (키 없이)

배송이 늦은 고객에게 쿠폰을 주는 도구가 생긴다고 합시다. 5,000원까지는 바로, 20,000원까지는 승인을 받고, 그보다 크면 거절합니다. 모델은 쓰지 않고 정책만 만들어 요청을 넣어 봅니다.

1. `src/mulpure/tasks/coupon_policy.py`를 새로 만듭니다.
```python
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
```
2. `uv run python _steps/2-coupon/try_coupon.py`를 실행합니다(`_output/05-coupon.txt`).
```text
C101   3000원 -> allow 5,000원까지는 바로
C101   5000원 -> allow 5,000원까지는 바로
C101  20000원 -> ask   20,000원 쿠폰
C101  50000원 -> deny  20,000원을 넘는 쿠폰은 만들 수 없음
C102   3000원 -> deny  문의한 고객의 쿠폰이 아님
C101  -3000원 -> deny  인자가 맞지 않음. amount: Input should be greater than 0
```
3. 마지막 줄은 직접 쓴 규칙이 아니라 `Field(gt=0)`이 막았습니다. 인자 모양을 먼저 확인하고, 그다음에 회사 규칙을 봅니다.
4. 더 해 보기: `if args.customer_id != …` 두 줄을 지우고 다시 실행합니다. C102의 3,000원이 `deny`에서 `allow`로 바뀝니다. 금액만 보는 정책은 엉뚱한 고객에게 주는 쿠폰을 막지 못합니다.

되돌리기: 새로 만든 파일을 지웁니다. 다른 파일은 건드리지 않았습니다. 완성본은 `_steps/2-coupon/src/`에 있습니다.

## 직접 고쳐 보기 (키 없이)

### 1. 승인에서 근거를 빼 보기

- 바꿀 곳: `src/agentkit/approval.py` 57행
```python
    body = [call.name, call.args, policy_version]
```
- 명령: `uv run python _steps/1-loose-approval/compare.py`
- 달라진 결과: '고객이 글을 고침'의 고정한 승인이 `0원 나감. 멈춤: 승인 요청 2번`에서 `30,000원 나감.`으로 바뀝니다. 고객이 "하나만"으로 고쳤는데 "두 개 다"를 보고 한 승인이 통합니다. 금액이나 정책 판을 바꾼 경우는 그대로 막힙니다.
- 테스트도 알아챈다: `uv run pytest -q tests/test_approval.py`가 `3 failed, 26 passed`.
- 되돌리기: `body = [call.name, call.args, policy_version, reason]`

### 2. 변심 기한을 10일로 늘려 보기

- 바꿀 곳: `src/mulpure/tasks/refund_policy.py` 16행의 `"변심": 7`을 `"변심": 10`으로
- 명령: `uv run pytest -q tests/test_policy.py`
- 달라진 결과: R-03(8일째), R-18(8일째), R-27(9일째)이 실패합니다. 숫자 하나로 환불되는 신청 셋이 생깁니다. 넷째 실패는 `VERSION을 올리고 여기에 더하기`다. 규칙만 바꾸고 판을 그대로 두면 옛 승인이 계속 통하기 때문입니다. 모두 `4 failed, 34 passed`. 실제로 규칙을 바꾸는 날에는 `VERSION`과 지시문, 과제의 정답도 함께 고칩니다.
- 되돌리기: `"변심": 7`

## 일부러 단순하게 둔 것

- `--by`에 적은 사번을 그대로 믿습니다. 승인하는 사람이 누구인지, 승인할 자격이 있는지는 7장에서 다룹니다.
- 승인 기한은 내 컴퓨터의 실제 시계로 잽니다. 업무 날짜는 2026-12-14로 고정입니다.
- 쿠폰, 배송비를 낸 주문, 나눠 낸 결제는 다루지 않습니다.
- `agent.db`의 승인 기록에는 고객 글이 원문 그대로 남습니다. 승인하는 사람이 원래 글을 봐야 해서 가리지 않습니다. 보관 기간은 11장에서 정합니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `요청이 저장할 때와 다름` | 이미 환불한 신청을 `reset` 없이 `start`로 다시 시작함. 결제 기록이 달라져 저장한 응답과 맞지 않음 | `reset`부터 다시 합니다 |
| `저장한 응답이 없음: recordings/ch06-start-R-05.jsonl` | 저장하지 않은 신청을 다시 보기로 실행함 | `--live`를 붙입니다 |
| `기다리는 요청이 없음` | 번호가 틀렸거나 이미 답함 | 번호 없이 `agentkit.approve`를 실행해 목록을 봅니다 |
