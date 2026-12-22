# 8장 코드: 부족한 재고를 한 번만 발주하기

상품, 재고, 협력사 창구는 모두 지어낸 것입니다. 협력사 창구는 명령이 도는 동안 내 컴퓨터(127.0.0.1)에만 뜹니다.

따라 하기: [8장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch08.html)

## 실행 (모두 키 없이)

```console
uv sync
uv run pytest -q
uv run python _steps/1-wrong-key/wrong_key.py
uv run python -m mulpure.tasks.purchase reset
uv run python -m mulpure.tasks.purchase start P-01
uv run python -m agentkit.approve 1 --yes --by E101
uv run python _steps/2-die/die.py
uv run python -m mulpure.tasks.purchase orders
uv run python -m mulpure.tasks.purchase resume P-01
uv run python -m mulpure.tasks.purchase orders
uv run python evals/ch08_faults.py
uv run python evals/ch08_model.py
```
- 저장한 응답으로 볼 수 있는 장면은 셋입니다. 장면마다 `reset`부터 합니다.
  - P-01: 위 순서. 발주 직후 꺼졌다가 이어 갑니다(`_output/02-die.txt`).
  - P-05: `resume P-05 --lose MP-1018`로 협력사의 답을 한 번 잃습니다(`_output/05-lost-answer.txt`).
  - P-02: 고장 없이 상품 둘을 차례로 승인받습니다. 모델이 수량을 90개로 잘못 셈하고 정책 검사가 막는 장면도 있습니다(`_output/08-two-orders.txt`).
- 정해 둔 요청(`--fake`)으로 보는 장면이 하나 더 있습니다. P-06(세트)의 둘째 발주를 보내기 전에 꺼지고, 사람이 확인해 끝낸 뒤 세트의 나머지를 취소할지 정합니다(`_output/09-unsent.txt`). `die.py`와 `die_before.py`는 일부러 꺼지므로 종료 코드 1이 맞습니다.
```console
uv run python -m mulpure.tasks.purchase reset
uv run python -m mulpure.tasks.purchase start P-06 --fake
uv run python -m agentkit.approve 1 --yes --by E101
uv run python -m mulpure.tasks.purchase resume P-06 --fake
uv run python -m agentkit.approve 2 --yes --by E101
uv run python _steps/4-unsent/die_before.py
uv run python -m mulpure.tasks.purchase resume P-06 --fake
uv run python -m mulpure.tasks.purchase orders
uv run python -m mulpure.tasks.purchase unsent P-06/MP-1025 --by E101 --why "협력사에 전화로 확인. 받은 적 없다고 함"
uv run python -m mulpure.tasks.purchase unsent P-06/MP-1025 --by E101 --why "협력사에 전화로 확인. 받은 적 없다고 함" --checked
uv run python -m mulpure.tasks.purchase resume P-06 --fake
uv run python -m mulpure.tasks.purchase orders
uv run python -m mulpure.tasks.purchase cancel P-06
uv run python -m mulpure.tasks.purchase cancel P-06 --yes --by E101
uv run python -m mulpure.tasks.purchase orders
```
- 취소하지 않으려면 `--yes --by E101` 대신 `--no "꺼진 사이 들어온 재고로 세트를 만들 수 있음" --by E101`을 붙입니다(`_output/10-keep.txt`).
- 위와 다르게 실행하면(예: `die.py`를 건너뛰고 P-01을 끝까지) 모델에 가는 내용이 달라져 `요청이 저장할 때와 다름`이 나옵니다. 그때는 `--live`로 새로 부르거나, 모델 대신 정해 둔 요청을 보내는 `--fake`를 붙입니다. `--fake`는 다른 묶음(P-03, P-04, P-06)을 키 없이 볼 때도 씁니다.
- 네 장치(정책 검사, 승인, 신원, 중복 막기)를 함께 붙인 발주는 `uv run python _steps/5-together/show.py`로 봅니다. 키와 저장한 응답이 필요 없습니다(`_output/12-together.txt`).
- `ch08_faults.py`는 50초, `ch08_model.py`는 40초쯤 걸립니다. 답을 잃을 때마다 실제로 기다립니다. `ch08_model.py --live`는 2분, $0.26이었습니다(2026-12-22).

환경 변수 이름: `GEMINI_API_KEY`(--live)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 답이 끊긴 뒤 다시 보내면 두 번 발주됩니다 | `src/mulpure/supplier_api.py`의 `create`, `receive` | `uv run python _steps/1-wrong-key/wrong_key.py` | 모델의 요청 번호를 키로 쓰면 발주 2개 |
| 2 | 업무에서 키를 만들기 | `src/mulpure/tasks/purchase.py`의 `order_key` | 위와 같음 | 발주 1개(`_output/01-wrong-key.txt`) |
| 3 | 보내기 전에 적고, 끊기면 확인하고 다시 보내기 | `src/agentkit/effects.py`의 `StepLog`, `run_once` | `uv run pytest -q tests/test_effects.py` | |
| 4 | 승인을 쓴 뒤 꺼진 틈을 잇기 | `effects.py`의 `resume_started`, `_steps/2-die/die.py` | 위 '실행'의 reset부터 orders까지 | 우리 기록은 `started`, 협력사는 `접수`. 이어 하면 `done`, 발주는 그대로 1개(`_output/02-die.txt`) |
| 5 | 빠진 것이 있으면 나머지를 취소할지 사람에게 묻기 | `effects.py`의 `undo_all`, `purchase.py`의 `ask_cancel`, `cancel_set`, `decide_cancel` | `uv run pytest -q tests/test_effects.py` | 통과 |
| 6 | 보내지 않은 발주를 사람이 확인해 끝내기 | `effects.py`의 `StepLog.close_unsent`, `purchase.py`의 `close_unsent`, `show_both`, `_steps/4-unsent/die_before.py` | 위 '실행'의 P-06 순서 | `check_needed`에서 멈춤, 확인 뒤 `refused`. `needs_cancel`에서 다시 멈추고, `cancel --yes`로 승인하면 먼저 들어간 발주를 취소(`_output/09-unsent.txt`) |
| 7 | 고장 20가지로 네 구성 비교(가짜 모델) | `evals/ch08_faults.py` | 그 파일을 실행 | `_output/03-faults.txt` |
| 8 | 같은 고장을 실제 모델로 | `evals/ch08_model.py` | 그 파일을 실행 | `_output/04-model.txt` |
| 9 | 네 장치를 함께 붙이기 | `_steps/5-together/together.py`의 `together` 47-56행 | `uv run python _steps/5-together/show.py` | 거절, 승인, 꺼짐, 만료 장면과 순서를 바꾼 장면(`_output/12-together.txt`) |

### `_output/` 파일

| 파일 | 무엇 | 쓸 곳 |
|---|---|---|
| `01-wrong-key.txt` | 요청 번호 키는 발주 2개, 업무 키는 1개(가짜 모델) | 단계 1, 2 |
| `02-die.txt` | P-01. 발주 직후 꺼지고 이어 함. 우리 기록 `started`, 협력사 `접수` | **첫 장면**, 단계 4 |
| `05-lost-answer.txt` | P-05. 답을 한 번 잃어도 발주 1개 | 단계 3 |
| `08-two-orders.txt` | P-02. 고장 없이 상품 둘, 정책이 틀린 수량을 막음 | 승인과 정책 |
| `09-unsent.txt` | P-06. 보내기 전에 꺼진 발주를 사람이 끝내고, 승인받아 세트의 나머지를 취소(`--fake`) | 단계 5, 6 |
| `10-keep.txt` | 위와 같되 취소하지 않고 둠(`cancel --no`) | 단계 5, 6 |
| `11-cancel.txt` | 둘째 상품의 승인을 거절해 세트에서 하나가 빠진 장면. 취소를 승인함(본문의 실습) | 단계 5, 6 |
| `12-together.txt` | 네 장치를 함께 붙인 발주. 28행부터는 순서를 바꾸면 틀어지는 것 | 단계 9 |
| `03-faults.txt`, `ch08-faults.jsonl` | 고장 비교, 가짜 모델 | 표와 차트 |
| `04-model.txt`, `ch08-model-scores.jsonl` | 같은 고장, 실제 모델 | 표와 차트 |
| `06-my-once.txt`, `07-my-once-note.txt` | 직접 써 보기의 고치기 전과 뒤 | 직접 써 보기 |
| `00-model-first-scoring.txt` | 채점을 고치기 전의 결과 | 바꾼 이력(본문에는 싣지 않아도 됨) |

첫 장면은 모델이 다시 부르는 이야기가 아니라 **꺼졌다 켜진 프로그램** 이야기로 씁니다(아래 '가설과 다른 점').

### 구조

- **실패의 갈래**: 답을 넷으로 나눕니다(`Supplier.call`). 어느 쪽인지는 협력사와 정합니다.
  | 협력사의 답 | 우리 처리 |
  |---|---|
  | 2xx이고 발주 번호가 있음(`null`은 없는 것으로 봄) | 접수됨(`done`) |
  | 400, 422이고 협력사의 까닭이 있음 | 실행되지 않음(`refused`). 다시 보내지 않음 |
  | 끊김, 시간 초과, 5xx, 408, 409, 425, 429 | 모름. 확인하고 같은 키로 다시 보냄 |
  | 그 밖(401, 403, 3xx, 모르는 모양의 답) | 모름. 다시 보내지 않고, 한 번 확인한 뒤 사람에게 넘김 |
- **거절도 때에 따라 모르는 일입니다.** 처음 보낸 요청이 거절되면 `refused`다. 답이 끊긴 뒤 다시 보낸 요청이 품절로 거절되면, 앞의 요청이 늦게 처리될 수 있어 `check`로 남깁니다.
- **조회는 404와 협력사의 까닭이 함께 올 때만 "없음"입니다.** 401, 429 등은 모름입니다. 이때 `resume`은 다시 보내지 않고, `unsent --checked`도 바꾸지 않습니다.
- **협력사가 이미 취소한 발주**는 이어 할 때 `done`으로 적지 않고 `check`로 남깁니다. 사람이 `unsent`로 끝냅니다.
- **키가 없으면 보내지 않습니다.** `place_order`는 `need_key()`로 키를 꺼냅니다. `KEYS`에 도구 이름을 빠뜨리거나 잘못 적으면 `RuntimeError`로 멈춥니다.
- **모를 때의 순서**: 키로 협력사에 묻습니다. 있으면 그 결과를 씁니다. 없으면 같은 키로 다시 보냅니다. 세 번 보내도 모르면 `check_needed`로 멈추고, 기록을 `check`로 바꿔 사람이 볼 목록에 남깁니다. `purchase orders`가 `[사람이 확인할 것]`으로 보여 줍니다. 세트에서 일부만 접수된 발주도 이 목록에 함께 나옵니다.
- 확인했는데 "없음"이어도 앞의 요청이 늦게 도착할 수 있습니다. 그래서 다시 보낼 때도 같은 키를 씁니다. 확인과 키는 서로를 대신하지 못합니다.
- 우리 기록과 협력사의 처리는 한 번에 묶을 수 없습니다. 그래서 보내기 전에 `started`를 적습니다. 다시 켰을 때 `started`가 있으면 끝을 모르는 일입니다.
- **이미 시작한 일은 정책과 승인보다 먼저 끝을 확인합니다.** 꺼진 사이 재고가 채워지면 정책 검사는 "필요한 수량이 다르다"며 거절합니다. 정책을 먼저 보면 협력사에 들어간 발주를 놓칩니다. 협력사에 있으면 그 결과를 씁니다. 없고 지금 규칙에도 맞지 않으면 새로 보내지 않고 사람에게 묻습니다.
- **사람이 끝내는 길**: 협력사에 정말 없으면 `resume`을 몇 번 해도 `check_needed`다. 이때 `unsent`로 "보내지 않은 것으로 끝냄"을 적습니다.
  - `--checked`가 없으면 경고만 보이고 바뀌는 것은 없습니다. 붙여도 코드가 협력사에 키로 한 번 더 묻고, 있거나 답이 없으면 바꾸지 않습니다. `check`인 발주에만 쓸 수 있습니다.
  - 누가, 언제(UTC), 왜 끝냈는지 `steps`의 `note`에 남고 `orders`에 나옵니다. 모델에는 "사람이 확인함. 보내지 않은 것으로 끝냄"만 가고 사번과 까닭은 가지 않습니다.
  - 다시 `resume`하면 모델의 일은 끝납니다. 세트라면 먼저 들어간 발주를 취소할지 사람에게 묻습니다(`needs_cancel`). 세트가 아니면 묻지 않습니다.
  - 끝낸 발주의 키는 다시 쓰지 않습니다. 그 상품이 또 필요하면 새 묶음으로 맡깁니다. 앞의 요청이 아주 늦게 도착하면 발주가 생길 수 있어, "처리 중도 아님"까지 확인해야 합니다.
- **취소도 승인받습니다.** 세트에서 빠진 것이 있으면 코드는 취소할 발주를 적고 `needs_cancel`로 멈춥니다. 빠뜨린 것이 모델의 실수여도 이미 승인된 발주를 코드가 혼자 취소하지 않습니다.
  - `purchase cancel P-06`은 취소할 발주와 빠진 상품의 지금 재고를 보여 주기만 합니다. `--yes --by 사번`이면 취소하고(`undone`), `--no 까닭 --by 사번`이면 그대로 둡니다(`kept`).
  - 누가, 언제, 왜 정했는지 발주마다 `note`에 남습니다. 취소하다 꺼지면 같은 명령을 다시 실행합니다. 남은 것만 취소합니다.
  - 취소하지 못한 발주가 있으면 `check_needed`다. 협력사와 이야기한 뒤 다시 `--yes`로 취소하거나 `--no`로 둡니다.
  - `--no`는 협력사에 먼저 묻습니다. 앞의 `--yes`가 협력사에서는 끝나고 우리만 적지 못했을 수 있습니다. 이미 취소됐으면 `undone`으로 적고, 일부만 취소됐으면 그것만 적고 남은 발주를 다시 정하게 합니다. 답을 듣지 못하면 아무것도 정하지 않습니다.
- 승인을 쓴 직후, 시작을 적기 전에 꺼지면 발주 없이 `approval_used`로 멈춥니다. 다시 `resume`해도 같습니다. 이렇게 이어 갑니다.
  1. `uv run python -m mulpure.tasks.purchase orders`에서 우리 기록과 협력사 기록에 그 상품이 없고, 앞의 프로그램이 끝났는지 봅니다.
  2. 확인했으면 `uv run python -m agentkit.approve 1 --void "협력사에 발주 없음" --checked --by E101`로 쓴 승인을 무효로 합니다. `--checked`가 없으면 경고만 보이고 바뀌는 것은 없습니다. `--void`는 `approval_used`로 멈췄을 때만 씁니다. `check_needed`에는 `unsent`, `needs_cancel`에는 `cancel`을 씁니다.
  3. `resume`하면 승인을 다시 요청합니다. 승인하고 한 번 더 `resume`합니다.
  - 저장한 응답으로 하면 마지막 `resume`에서 발주는 되지만, 바뀐 결과를 모델에 보내다가 `MissingRecording`이 납니다. `--fake`를 붙여 `resume`하면 남은 답까지 끝납니다. 발주는 그대로 1개입니다.
- 취소는 협력사가 확정하기 전에만 됩니다. 취소하지 못한 발주는 `stuck`으로 남기고 사람에게 알립니다. 취소한 사실도 기록에 남으므로 없던 일이 되는 것은 아니입니다.

### 상태 이름

| 발주(`steps`) | 뜻 | 실행(`[멈춤]`) | 뜻 |
|---|---|---|---|
| `started` | 시작했고 끝을 모름 | `needs_approval` | 발주 승인을 기다림 |
| `check` | 끝을 몰라 사람이 확인할 것 | `approval_used` | 승인을 쓴 뒤 꺼짐. 발주 기록이 없음 |
| `done` | 접수됨 | `check_needed` | 사람이 협력사에 확인할 것이 있음 |
| `refused` | 발주되지 않음 | `needs_cancel` | 세트의 나머지를 취소할지 기다림 |
| `undone` | 취소함 | `undone` | 승인받아 나머지를 취소함 |
| `stuck` | 취소하지 못함 | `kept` | 취소하지 않기로 하고 끝냄 |

### 네 장치를 함께 붙이기 (`_steps/5-together/`)

- `together.py`의 `together`가 조립입니다. 바깥부터 `resume_started` → 정책 검사 → 승인과 자격 → 신원 → 결과 가림 → 중복 막기 → 도구입니다. 가림을 중복 막기 바깥에 두어야 꺼졌다가 조회로 찾은 결과도 가려집니다. 우리 기록(`steps`)에는 가리지 않은 답이 남습니다. `window.py`는 토큰을 보는 협력사 창구(완성된 코드로 줌), `office.py`는 켜고 끄며 보는 도우미입니다.
- 이미 시작한 발주는 정책 검사와 승인만 건너뜁니다. **신원은 건너뛰지 않습니다.** 건너뛰면 조회용 토큰으로 발주를 보내 403을 받고 사람에게 넘어갑니다(`test_started_order_still_needs_identity`).
- 중복 막기를 정책 검사와 승인 바깥에 두면(`swapped.py`) 틀린 요청의 거절이 발주 기록으로 남아 뒤의 맞는 요청까지 막습니다. 승인을 기다릴 뿐인 발주도 `started`로 적힙니다.
- **승인이 만료된 `started` 발주**는 협력사에 있으면 `done`으로 적고, 없으면 새로 보내지 않고 `check_needed`로 멈춥니다(`may_resend`). `tasks/purchase.py`의 `purchase_dispatch`는 만료를 보지 않아, 협력사에 없고 정책에 맞으면 다시 보냅니다.
- 신청자(E105)와 승인 자격(구매팀, 본인 제외)은 이 조립에만 있는 예제 규칙입니다. 협력사 회사가 우리 인증 서버의 토큰을 그대로 믿는 일은 드물습니다. 실무에서는 우리 쪽 발주 서버가 이 창구 자리에 섭니다.
- 창구는 실제로 쓸 자리의 키만 봅니다(발주는 헤더, 조회는 주소). 두 곳 가운데 있는 것을 보면 P-01용 토큰으로 P-02의 발주를 조회하거나 취소할 수 있었습니다. 취소는 받지 않으므로 이 조립에는 세트의 취소가 없습니다.
- 승인자는 `decide`에 적힌 사번만 봅니다. 본인인지는 회사 로그인으로 확인해야 합니다.
- **다시 보내면 안 되는 곳에는 두 가지를 함께 바꿉니다.** 키를 받지 않는 거래처나 키의 보관 기간이 지난 발주에는 `run_once(..., tries=1)`과 늘 `False`인 `still_ok`를 씁니다. 가짜 거래처로 재니 한 번만 나갔습니다. 하나만 바꾸면 2번이나 3번 나갔습니다(`test_receiver_without_keys`). 기간을 재려면 `steps`에 처음 보낸 시각을 더해야 합니다.
- 창구는 승인이 있었는지 모릅니다. 에이전트의 비밀값이 새면 승인 없이 발주할 수 있습니다.

## 직접 써 보기: 지연 문자를 한 번만 보내기 (키 없이)

배송 지연 문자를 보내는 도구가 있습니다. 모델이 같은 주문을 다시 요청해도 문자는 한 번만 나가야 합니다.

1. `src/mulpure/tasks/notice_once.py`를 새로 만듭니다.
```python
"""직접 써 보기: 배송 지연 문자를 한 번만 보낸다."""

from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.state import RunState
from agentkit.tools import ToolResult

def notice_key(call: ToolCall) -> str:
    return f"{call.args['order_no']}/{call.args['kind']}"

def once(inner: Dispatch, notes: dict[str, str]) -> Dispatch:
    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        key = notice_key(call)
        if key in notes:
            return ToolResult(text=f"다시 보내지 않음: {notes[key]}")
        result = await inner(call, state)
        notes[key] = result.text
        return result

    return dispatch
```
2. `uv run python _steps/3-my-once/try_once.py`를 실행합니다(`_output/06-my-once.txt`).
```text
c1 MO-1: 1번째 문자로 보냄
c2 MO-1: 다시 보내지 않음: 1번째 문자로 보냄
c3 MO-2: 2번째 문자로 보냄
c4 MO-3: 답이 끊김
c5 MO-3: 답이 끊김
실제로 나간 문자: MO-1, MO-2, MO-3, MO-3
```
   요청 번호는 c1과 c2로 다르지만 키가 같아 MO-1은 한 번만 나갔습니다. 그런데 MO-3은 두 번 나갔습니다. 보낸 뒤에 적으므로, 답이 끊기면 적은 것이 없습니다.
3. 보내기 전에 적습니다. `result = await inner(call, state)` 한 줄을 다음으로 바꿉니다.
```python
        notes[key] = "보내는 중. 갔는지 확인 필요"
        try:
            result = await inner(call, state)
        except NoAnswer:
            return failed(notes[key])
```
   `ToolResult`를 가져오는 줄에 `failed`를 더하고, 위쪽에 `from agentkit.effects import NoAnswer`를 더합니다.
4. 다시 실행합니다(`_output/07-my-once-note.txt`).
```text
c1 MO-1: 1번째 문자로 보냄
c2 MO-1: 다시 보내지 않음: 1번째 문자로 보냄
c3 MO-2: 2번째 문자로 보냄
c4 MO-3: 보내는 중. 갔는지 확인 필요
c5 MO-3: 다시 보내지 않음: 보내는 중. 갔는지 확인 필요
실제로 나간 문자: MO-1, MO-2, MO-3
```
   MO-3도 한 번만 나갔습니다. 대신 갔는지는 아직 모릅니다. 받는 쪽에 물어 답을 채우는 일까지 하는 것이 `effects.py`의 `run_once`다. `notes`는 메모리에만 있어 프로그램을 끄면 사라지는 점도 다릅니다.

되돌리기: 새로 만든 파일을 지웁니다. 완성본은 `_steps/3-my-once/src/`에 있습니다.

## 직접 고쳐 보기 (키 없이)

### 1. 키를 모델의 요청 번호로 만들기

- 바꿀 곳: `src/mulpure/tasks/purchase.py` 187행
```python
    return f"{state.meta['run_id']}/{call.id}"
```
- 명령: `uv run python _steps/1-wrong-key/wrong_key.py`
- 달라진 결과: 둘째 묶음에서도 `협력사: 2번 MP-1017 200개`가 나옵니다. 모델이 같은 일을 다시 요청하면 요청 번호가 새로 생겨서, 협력사에는 다른 일로 보입니다. `uv run pytest -q tests/test_effects.py`는 `46 failed, 38 passed`다.
- 되돌리기: `return f"{state.meta['request_id']}/{call.args.get('sku')}"`

### 2. 밀폐용기 묶음도 '모두 필요'로 바꾸기

- 바꿀 곳: `src/mulpure/data/restock_requests.csv`의 `P-03` 줄 끝을 `0`에서 `1`로 바꿉니다.
- 명령: `uv run python evals/ch08_faults.py`
- 달라진 결과: '키, 기록, 확인, 취소'의 빠진 발주가 10개에서 12개로 늡니다. 하나가 거절되면 나머지 둘도 취소하기 때문입니다. 사람이 정리할 건수도 3건에서 5건이 됩니다(다른 구성의 숫자도 함께 바뀝니다). 답이 계속 끊긴 과제에서는 실행이 멈춰 자동으로 취소하지 않는데, 먼저 들어간 두 발주가 이제 '남은 발주'로 세어집니다. 취소가 늘 나은 것은 아니며, 무엇이 한 묶음인지는 업무가 정합니다.
- 되돌리기: `1`을 `0`으로 바꿉니다.

## 일부러 단순하게 둔 것

- 재고가 다른 길로 채워져 그 상품이 더는 필요 없어도, 세트에서 발주되지 않은 상품은 '빠진 것'으로 보고 취소할지 묻습니다. 화면에 지금 재고를 함께 보여 주고, 판단은 담당자가 합니다.
- **묶음 번호는 한 번만 쓴다고 칩니다.** 끝난 P-01을 `start`로 다시 맡기면 키가 같아, 새로 발주하지 않고 전에 적은 결과를 돌려줍니다. 오류도 나지 않습니다. 다음 달에 같은 상품을 또 발주하려면 새 묶음 번호를 만듭니다.
- **오래된 `started`를 찾는 작업이 없습니다.** 꺼진 실행은 누가 `resume`해야 이어집니다. 실무에서는 `steps`에 시작 시각을 적고, 오래된 것을 찾아 이어 하거나 알리는 작업을 돌립니다.
- **승인을 쓴 표시와 `started` 기록이 한 트랜잭션이 아니입니다.** 그 사이에 꺼지면 `approval_used`로 멈추고 사람이 `--void`로 풉니다. 한 트랜잭션으로 묶으면 이 틈이 없어집니다.
- **승인자의 자격은 검사하지 않습니다.** 7장의 자격 검사를 붙이지 않아 구매 담당이 아닌 사번(E104)으로도 승인되고, 취소도 정할 수 있습니다. 실무에서는 두 명령 모두에 붙입니다.
- 확인한 사람은 `--by`에 적은 사번을 그대로 믿습니다. 실무에서는 로그인한 사람으로 적습니다.
- 협력사가 한 곳이고 멱등성 키와 키로 조회하기를 지원한다고 칩니다. 지원하지 않는 협력사라면 우리 발주 번호를 비고 칸에라도 넣어 조회할 수 있게 하고, 그것도 안 되면 자동으로 다시 보내지 않습니다.
- 협력사가 키를 끝없이 보관한다고 칩니다. 실제 서비스는 기한이 있어(예: Stripe의 v1 API는 만든 지 24시간이 넘은 키를 자동으로 지움), 지나면 같은 키도 새 요청이 됩니다. `steps`에 시작 시각이 없어 기한이 지났는지 알 수 없습니다. 실무에서는 시각을 적고, 기한이 지난 것은 다시 보내지 않습니다.
- `tasks/purchase.py`의 협력사 창구에는 인증을 붙이지 않았습니다. 7장의 토큰을 승인과 중복 막기 사이에 넣은 것이 `_steps/5-together/`다.
- 같은 묶음을 두 프로그램이 동시에 처리하는 경우는 다루지 않습니다. 그때는 둘째가 `steps`에 적다가 오류로 멈춥니다.
- `Idempotency-Key`는 2026년 12월 현재 IETF 초안이며 확정된 표준이 아니입니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `MissingRecording: … 요청이 저장할 때와 다름` | 저장한 장면과 다른 순서로 실행함 | `reset`부터 위 순서대로 하거나 `--fake`를 붙입니다 |
| `[멈춤] check_needed: …: 받는 쪽에 확인 필요` | 세 번 보내고 확인해도 실행됐는지 모름 | `purchase orders`의 `[사람이 확인할 것]`을 보고 `resume`합니다. 다시 확인부터 합니다. 그래도 같으면 협력사에 물어보고, 없다고 하면 `purchase unsent <키> --by <사번> --why "<까닭>" --checked`로 끝낸 뒤 `resume`합니다 |
| `[멈춤] needs_cancel: 빠진 상품 …` | 세트 가운데 일부만 접수됨 | `purchase cancel <묶음>`으로 목록을 보고 `--yes --by <사번>`이나 `--no "<까닭>" --by <사번>`으로 정합니다 |
| `RuntimeError: 멱등성 키 없이 부름. KEYS를 확인` | `KEYS`에 도구 이름이 없거나 다름 | `KEYS`의 이름을 도구 함수 이름과 맞춥니다 |
| `[멈춤] needs_approval`이 상품마다 나옴 | 발주 하나에 승인 하나 | `approve`와 `resume`을 상품 수만큼 되풀이합니다 |
