# 1장 코드: 재고 문의에 답하기

따라 하기: [1장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch01.html)

## 실행

```console
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.stock "대나무 도마 큰 거 몇 개 남았어요?"
uv run python evals/ch01_loops.py
```
실행은 `code/ch01`에서 합니다. 키는 `code/.env` 하나에 적으면 모든 장이 읽습니다. 장 폴더에 `.env`가 따로 있으면 그것을 먼저 읽습니다.

다른 문장으로 물으려면 키를 적고 `--live`를 붙입니다. 묻기 명령의 `--live`는 답을 보여 주기만 하고 저장하지 않습니다. `recordings/`를 바꾸는 것은 `evals/ch01_loops.py --live`뿐입니다.

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 함수에서 도구 설명 만들기 | `src/agentkit/tools.py`, `src/mulpure/tasks/stock.py:26-62` | `uv run python _steps/1-one-call/one_call.py`(키 필요) | `_output/03-one-call.txt`: 글은 비어 있고 도구 요청만 옵니다 |
| 2 | 도구를 더 찾지 않을 때까지 되풀이하기 | `_steps/2-first-loop/src/`의 두 파일, `src/agentkit/state.py` | `loop.py`와 `stock.py`를 복사해 두고 두 파일을 덮어쓴 뒤 `uv run python -m mulpure.tasks.stock "…" --live`. 끝나면 완성본으로 되돌립니다 | `_output/04-first-loop.txt` |
| 3 | 멈춤 조건, 진행 보여 주기, `StopRun` 더하기 | `src/agentkit/loop.py` | `uv run python -m mulpure.tasks.stock "…"` | `_output/01-ask.txt` |
| 4 | 구성 비교와 멈춤 조건 시험 | `evals/ch01_loops.py` | `uv run python evals/ch01_loops.py` | `_output/02-loops.txt` |

## 멈춘 까닭

`done`일 때만 답이 있습니다. 나머지는 `max_model_calls`, `repeated_call`, `empty_reply`(빈 응답), `incomplete_reply`(길이 제한 등으로 끊긴 응답)입니다. 끊긴 응답은 글이 있어도 답으로 쓰지 않고, 함께 온 도구 요청도 실행하지 않습니다. 이어 하지 말고 새로 시작합니다. 예전에 저장한 응답에는 이 상태가 없어 온전한 것으로 읽습니다. 끊긴 응답은 테스트에서만 확인했고 실제 모델에서 일부러 만들어 보지는 못했습니다.

도구 이름이 겹치면 `make_dispatch`가 `ValueError`로 멈춥니다. `_steps/2-first-loop`에는 이 검사와 끊긴 응답 처리가 아직 없습니다.

## 직접 써 보기: 도구를 실행하기 전에 끼어들기 (키 없이)

3장의 가림, 5·6장의 정책과 승인이 모두 이 모양입니다. `dispatch`를 받아, 앞뒤에 할 일을 더한 `dispatch`를 돌려줍니다.

1. `src/agentkit/loop.py` 맨 끝에 더합니다.
```python
def with_notice(inner: Dispatch) -> Dispatch:
    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        print(f"[실행 전] {call.name} {call.args}")
        return await inner(call, state)

    return dispatch
```
2. `src/mulpure/tasks/stock.py`의 `agentkit.loop` import 아래에 한 줄을 더합니다.
```python
from agentkit.loop import make_dispatch, with_notice
```
3. 같은 파일 `answer_stock`의 `return await run_agent(…)` 세 줄을 다음으로 바꿉니다.
```python
    tools = stock_tools(db, totals)
    dispatch = with_notice(make_dispatch(tools))
    return await run_agent(state, llm, tools, dispatch, limits, watch)
```
4. `uv run python -m mulpure.tasks.stock "대나무 도마 큰 거 몇 개 남았어요?"`를 실행합니다. 도구마다 `[실행 전]` 줄이 끼어듭니다(`_output/05-notice.txt`). 모델에 보내는 내용은 그대로라 저장한 응답으로 다시 볼 수 있습니다. `evals/ch01_loops.py`의 숫자와 테스트도 같습니다.
5. 더 해 보기: `return await inner(call, state)`를 `raise StopRun("needs_approval", call.name)`으로 바꾸고 다시 실행합니다. 도구를 하나도 실행하지 않고 `[멈춤] needs_approval: find_products`로 끝납니다(`_output/06-stop-before.txt`). 6장의 승인이 여기서 시작합니다. 이 상태로 `evals/ch01_loops.py`를 돌리면 숫자가 달라지므로 먼저 되돌립니다.

되돌리기: 1~3에서 더한 줄을 지우고 `answer_stock`의 세 줄을 되살립니다. 시작하기 전에 두 파일을 복사해 두면 쉽습니다. 완성본은 `_steps/3-notice/src/`에 있습니다.

## 직접 고쳐 보기 (키 없이)

- **같은 요청을 한 번만 허락하기.** `src/agentkit/loop.py`의 `max_same_calls: int = 2`를 `1`로 바꾸고 `uv run python evals/ch01_loops.py`를 실행합니다. 마지막 줄이 `모델 3번, repeated_call`에서 `모델 2번, repeated_call`로 바뀌고 나머지 출력은 같습니다. 실제 모델은 이 문의들에서 같은 요청을 되풀이하지 않았다는 뜻입니다. `2`로 되돌립니다.

## 자주 만나는 오류

| 오류 | 원인 | 해결 |
|---|---|---|
| `400 … missing a thought_signature` | 모델 응답에서 글과 도구 요청만 골라 돌려줌 | `Message.raw`를 받은 그대로 돌려줍니다 |
| 상태가 `max_model_calls`로 끝나고 답이 비어 있음 | 도구를 찾는 중에 호출 상한에 닿음 | 기록을 보고 도구를 고칩니다. 상한부터 올리지 않습니다 |
| `MissingRecording` | 저장하지 않은 문장으로 다시 보기 | `--live` |
