# 부록 3 코드: 환불 승인을 웹 화면으로

6장의 환불 승인을 터미널 명령 대신 웹 화면의 버튼으로 받습니다. 회사, 고객, 결제는 모두 지어낸 모의 자료입니다. 이 폴더만으로 실행됩니다. `other-langs/`는 다른 언어 MCP 서버를 붙이는 따로 된 실습이며 그 폴더의 안내를 봅니다.

따라 하기: [부록 3 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/appendix3.html)

## 실행 (키 없이)

```console
uv sync
uv run python -m mulpure.tasks.refunds reset
uv run python -m mulpure.tasks.refunds start R-01
uv run python -m mulpure.tasks.refunds start R-08
uv run python -m mulpure.refund_web
```
http://127.0.0.1:8000 을 열어 `E103 박다솔 (고객지원팀)`으로 로그인하고 승인하거나 거절합니다. 둘째 터미널에서 작업자를 띄웁니다.
```console
uv run python -m mulpure.refund_worker
```
화면을 새로 고치면 결과가 보입니다. 둘 다 Ctrl+C로 끝냅니다. 확인은 `uv run pytest -q`(37개).

- `start`는 6장에서 저장한 Gemini의 응답을 다시 봅니다(R-01과 R-08만). `--live`로 새로 부를 수 있습니다.
- 작업자는 **가짜 모델**(`closing_llm.py`)로 끝맺습니다. 거절한 까닭을 독자가 마음대로 적으므로 저장한 응답과 맞지 않아서입니다. 환불, 정책 검사, 승인은 모두 6장의 진짜 코드가 합니다. `--live`를 붙이면 Gemini가 끝맺습니다(해 보지 않음).
- 환경 변수 이름: `GEMINI_API_KEY`(`--live`에만).

## 단계표

| 단계 | 무엇을 왜 | 파일과 보여 줄 코드 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 승인 목록. 고객 글은 글자로만 보입니다 | `src/mulpure/refund_page.py:23-25`(`safe`), `:57-73`(`ticket_card`), `:76-88`(폼을 나눈 까닭) | 위 실행의 reset, start 두 번, `refund_web` | `assets/appendix3-shot-1-list.png`, `_output/01-start.txt`. 스크립트를 적은 글은 `appendix3-shot-4-script.png`, `_output/04-script.txt` |
| 2 | 결정 저장. 사번은 로그인에서, 자격은 서버가 확인 | `src/mulpure/refund_web.py:56-58`(`may_approve`), `:155-175`(`answer`의 확인 순서: 토큰, 자격, 본 내용, 답) | 화면에서 1번 승인, 2번에 까닭을 적고 거절 | `appendix3-shot-2-saved.png`: 저장됐지만 환불은 아직 0원 |
| 3 | 이어 하기. 작업자 프로세스가 답이 난 실행을 찾아 하나씩 잡습니다 | `src/mulpure/refund_worker.py:22-33`(할 일 찾기), `:48-58`(잡고 놓기), `:60-69`(이어 하기), `src/agentkit/claims.py:41-53`(`take`) | `refund_worker` | `appendix3-shot-3-done.png`, `_output/03-worker.txt`. 승인 뒤 고객 글이 바뀌면 `appendix3-shot-5-changed.png` |
| 4 | 작업자를 일부러 꺼 봅니다 | `_steps/1-crash/crash.py`, `src/mulpure/refund_worker.py:71-81`(`fill_paid`) | `uv run python _steps/1-crash/crash.py` | `_output/05-crash.txt`. 아래 '언제 꺼졌는가'를 봅니다 |
| 5 | 직접 써 보기 | `src/mulpure/my_rule.py` | 아래 | `_output/06-my-rule.txt` |

화면에서 누른 순서와 그때 보인 글은 `_output/02-browser.txt`에 있습니다(Playwright로 실제 Chromium을 눌러 얻음).

### 언제 꺼졌는가 (`_output/05-crash.txt`)

작업자를 실제로 끄고 다시 띄웁니다. 6분은 기다리지 않고 시계만 돌립니다. 어느 때든 환불은 한 번을 넘지 않습니다.

| 꺼진 때 | 꺼진 직후 | 다시 띄우면 |
|---|---|---|
| 환불한 결과를 저장한 뒤 | 78,000원, `running` | 남은 끝맺음만 합니다 |
| 환불하고 저장하기 전 | 78,000원인데 상태는 아직 `needs_approval` | `fill_paid`가 결제 기록에서 결과를 찾아 채우고 "환불함"으로 끝납니다 |
| 승인을 쓰고 환불하기 전 | 0원 | `approval_used`로 멈춰 사람에게 넘깁니다 |

둘째 줄은 처음에 틀렸습니다. `fill_paid`가 없으면 정책 검사가 "이미 환불한 신청"이라고 거절하고, 답은 **"환불하지 않았습니입니다. 결론: 환불 안 함"으로 끝납니다. 돈은 나갔습니다.** 결제 기록과 실행 상태가 다른 파일이라 한 번에 저장할 수 없어서 생기는 틈입니다. 6장의 `resume`에는 이 보완이 없습니다. 고객에게 알릴 때는 모델의 말이 아니라 결제 기록의 금액을 봅니다. 화면도 결제 기록을 보여 줍니다.

### 멈춘 실행을 사람이 되살리기

- `멈춤. 결제 기록을 사람이 확인`(`approval_used`): 앞의 작업자가 끝났는지, 결제사에서 환불되지 않았고 처리 중도 아닌지를 먼저 봅니다. **환불한 금액이 0원이어도 바로 무효로 하지 않습니다.** 느린 작업자가 조금 뒤에 환불할 수 있습니다. 확인했으면 아래처럼 무효로 합니다. 작업자가 새 승인 요청을 만들고, 화면에서 다시 승인하면 환불합니다.
```console
uv run python -m agentkit.approve 1 --void "환불되지 않음" --by E103 --checked
```
- `3번 실패해 멈춤. 사람이 확인`: 모델 서버 고장처럼 같은 실행이 이어서 3번 실패했습니다. 원인을 고치고 `uv run python -m mulpure.refund_worker --retry`로 작업자를 다시 띄웁니다. 화면에 이 말이 보인 뒤에 띄워야 합니다. `--retry`는 켤 때 한 번만, 5분 기한이 지난 실행만 되살립니다.

### 6장이 권한 구성과 맞춰 보기

- **큐 표를 따로 만들지 않았습니다.** 승인 기록이 곧 할 일 목록입니다. 작업자는 '끝나지 않았고 마지막 승인 요청에 답이 난 실행'을 찾습니다(`READY`). 웹 서버가 답을 저장한 바로 뒤에 꺼져도 할 일을 잃지 않습니다.
- **실행 하나는 한 작업자만.** `claims` 표에 이름과 기한(5분)을 적는 SQL 한 번이 성공한 작업자만 이어 합니다. 걸음마다 기한을 늘리고, 이미 남의 것이 됐으면 상태를 저장하지 않고 멈춥니다.
- 작업자가 꺼지거나 오류가 나면 표시가 남아, 5분이 지나야 다시 잡힙니다. 표시에 잡은 횟수도 적어, 이어서 3번 실패하면 멈추고 화면에 알립니다.
- **기한은 가장 오래 걸리는 한 걸음보다 길어야 합니다.** 이 책의 Gemini 호출은 60초까지 기다립니다. 부록 2의 사내 모델처럼 20분을 기다리면 `hold`를 늘립니다.
- `start`와 `resume` 명령도 같은 표시를 잡습니다. 작업자가 하는 중인 실행이면 시작하지 않고, 명령이 하는 중인 실행은 작업자가 건너뜁니다.
- 폼에는 승인 요청의 지문(`seen`)이 들어 있습니다. 화면을 연 뒤 같은 번호가 다른 요청이 됐으면(`agent.db`를 새로 만든 때) 저장하지 않습니다.
- 환불이 두 번 나가지 않게 하는 것은 이 표시가 아니라 6장의 `desk.use`다.

## 직접 써 보기: 사번마다 승인할 수 있는 금액 (키 없이)

1. `src/mulpure/my_rule.py`를 새로 만듭니다. 직원과 승인 요청을 받아 승인해도 되면 `True`를 돌려줍니다.
```python
"""직접 써 보기: 사번마다 승인할 수 있는 금액."""

from agentkit.approval import Ticket

LIMITS = {"E103": 100_000, "E101": 1_000_000}

def my_rule(employee: dict, ticket: Ticket) -> bool:
    """적어 둔 금액까지만 승인할 수 있다. 없는 사번은 0원."""
    limit = LIMITS.get(employee["employee_id"], 0)
    return int(ticket.args["amount"]) <= limit
```
2. `uv run python _steps/2-amount-limit/try_my_rule.py`를 실행합니다. 1번은 78,000원, 2번은 284,000원입니다.
```text
E104: 보이는 요청 없음
  1번 승인을 보냄: 서버가 거절함
  2번 승인을 보냄: 서버가 거절함
E103: 보이는 요청 1
  1번 승인을 보냄: 서버가 받음
  2번 승인을 보냄: 서버가 거절함
E101: 보이는 요청 1, 2
  1번 승인을 보냄: 서버가 받음
  2번 승인을 보냄: 서버가 받음
```
버튼이 안 보여도 요청을 직접 보낼 수 있어, 서버는 목록을 그릴 때와 답을 받을 때 같은 규칙을 두 번 씁니다.

3. 화면에 끼우려면 `refund_web.py`의 `main`에서 `RefundWeb().app`을 `RefundWeb(rule=my_rule).app`으로 바꾸고 위에서 불러옵니다.

되돌리기: 새 파일을 지웁니다. 완성본은 `_steps/2-amount-limit/src/`에 있습니다.

## 시험 37개가 확인하는 것

| 경우 | 결과 | 시험 |
|---|---|---|
| 승인 | 웹은 저장만, 작업자가 한 번 환불 | `test_web.py`, `test_worker.py` |
| 거절 | 까닭이 없으면 저장하지 않음. 이어 하면 환불 없이 끝남 | 위와 같음 |
| 기한 지남 | 버튼이 없고, 보내도 저장하지 않음. 승인한 뒤 작업자가 늦으면 무효로 하고 다시 요청 | 위와 같음 |
| 버튼 두 번 | 두 번째는 저장하지 않고 누가 답했는지 알림 | `test_second_press_changes_nothing` |
| 두 사람이 동시에 | 한 사람의 답만 저장(화면 서버 둘, 5번 되풀이) | `test_two_people_press_together` |
| 작업자 둘이 동시에 | 하나만 이어 함. 답도 환불도 하나 | `test_two_workers_at_once` |
| 작업자가 도중에 꺼짐 | 프로세스를 실제로 끄고 다시 띄움 | `test_crash.py` |
| 환불한 바로 뒤 저장 전에 꺼짐 | 답이 결제 기록과 같음 | `test_killed_before_saving_the_refund` |
| `approval_used`를 무효로 한 뒤 | 작업자가 새 승인을 요청하고, 승인하면 한 번 환불 | `test_voided_run_asks_again` |
| 작업자가 도는 동안 `start`를 다시 씀 | 서로 가로채지 않음 | `test_started_run_…`, `test_start_does_not_…` |
| 이어서 3번 실패 | 네 번째는 하지 않고 화면에 보임. `--retry` 뒤에 끝남 | `test_three_failures_…` |
| 옛 화면의 번호가 다른 신청이 됨 | 409, 저장하지 않음 | `test_number_used_again_…` |
| 자격 없는 사번, 로그인 뒤 팀이 바뀐 사번 | 목록이 비고, 직접 보내도 403 | `test_unqualified_…`, `test_moved_…` |
| 폼에 남의 사번을 적음 | 무시하고 로그인한 사번을 적음 | `test_employee_number_in_the_form_is_ignored` |
| 고객 글과 거절 까닭 속 스크립트 | 글자로 보임. 글 방향을 뒤집는 글자도 표기로 보임 | `test_script_…` |
| 승인 뒤 고객이 글을 고침 | 옛 승인은 무효, 새 요청이 목록에 뜸 | `test_words_changed_…` |

보호 장치를 하나씩 뺀 열일곱 가지 코드로 시험을 돌려, 모두 시험이 실패하는 것을 확인했습니다.

## 일부러 단순하게 둔 것과 실무에서 바꿀 점

- **로그인은 비밀번호가 없는 모의입니다.** `show_login`과 `login`을 사내 로그인(SSO)으로 바꿉니다. 로그인한 사람은 서버 메모리에만 있어 서버를 다시 띄우면 모두 다시 로그인하고, 만료와 로그아웃이 없습니다.
- http라서 쿠키에 `secure`를 켜지 않았습니다. https 뒤에 두고 `secure=True`를 더합니다. 화면은 내 컴퓨터(127.0.0.1)에만 열립니다.
- 다른 사이트가 보내는 요청은 쿠키의 `SameSite=Lax`와 화면마다 넣은 토큰 두 겹으로 막습니다. `Strict`를 쓰지 않은 까닭은 메신저로 받은 승인 링크를 누를 때 로그인이 풀려 보이기 때문입니다.
- 자격은 웹 서버가 답을 저장할 때만 확인합니다. 파일을 직접 고치거나 6장의 `approve` 명령을 쓰면 이 확인을 거치지 않습니다. 7장의 `with_approver`를 작업자에 더하면 실행 직전에 한 번 더 확인합니다.
- 승인 요청이 생겼다고 알리는 일, 기한이 지난 요청을 다시 올리는 일은 없습니다. 화면에는 '기한이 지남'으로 남습니다.
- 실패하면 늘 5분을 쉽니다. 쉬는 시간을 점점 늘리거나 담당자에게 알리지는 않습니다.
- 모의 결제는 신청 하나에 한 번만 환불합니다. 실제 결제에는 멱등성 키를 붙여(8장), 사람이 잘못 확인해 무효로 해도 두 번 나가지 않게 합니다.
- 받아들일 주소 이름(`Host`)을 정해 두지 않았습니다. 회사에서 열 때는 Starlette의 `TrustedHostMiddleware`를 더합니다.
- SQLite 파일 하나를 한 컴퓨터에서 나눠 씁니다. 여러 컴퓨터의 작업자, 큐 제품, 순서 보장은 이 책의 범위 밖입니다.
- 이미 끝난 신청을 `start`로 다시 시작하지 않습니다. 6장과 같이 `reset`부터 합니다. 승인 기록이 남아 있어 저장한 응답과 어긋납니다. 작업자와 겹치는 것만 코드가 막습니다.
- `reset`은 화면과 작업자를 끄고 합니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `[Errno 98] error while attempting to bind on address ('127.0.0.1', 8000): address already in use` (macOS는 번호가 다를 수 있음) | 8000번을 다른 프로그램이 씀 | `--port 8001`을 붙이고 그 주소로 엽니다 |
| 승인했는데 계속 '작업자가 이어 할 차례', 작업자 화면도 조용함 | 작업자를 켜 둔 채 `reset`을 해서 지운 파일을 보고 있음 | 화면과 작업자를 끄고 `reset`한 뒤 다시 띄웁니다 |
| `다른 작업자가 하는 중이거나 3번 실패해 멈춘 실행` | 작업자가 그 실행을 잡고 있거나, 꺼진 작업자의 표시가 남음 | 5분을 기다립니다. 화면에 3번 실패로 보이면 `--retry` |
| `MissingRecording: 저장한 응답이 없음: recordings/ch06-resume-R-08.jsonl` | 6장처럼 `refunds resume`으로 이어 함 | `refund_worker`로 이어 합니다 |
| `MissingRecording: start#1/03-…` | 이미 끝난 신청을 다시 `start`함 | 돈은 그대로입니다. 실행 상태가 `running`으로 바뀌어 작업자가 이어 하지 못하므로 `reset`부터 다시 합니다 |

## 못 해 본 것

- 작업자의 `--live`(Gemini로 끝맺기). 거절 까닭을 읽은 모델이 다른 금액으로 다시 요청하는 경우는 가짜 모델로만 확인했습니다.
- macOS와 Windows, Chromium 말고 다른 브라우저, 화면 낭독기, 휴대전화 화면.
- 실제 사내 로그인(SSO)과 https, 여러 컴퓨터에서 작업자를 나눠 띄우기, 오래 켜 두기.

## 고정 버전 (2026-12-22, Linux x86_64, Python 3.12.3, uv 0.11.32)

starlette 1.11.2, uvicorn 0.58.0, python-multipart 0.0.37(폼 읽기, 6장에서는 mcp가 함께 설치하던 것), pydantic 2.14.4, google-genai 3.12.0, python-dotenv 1.2.4. 시험용 httpx2 2.18.1, pytest 9.2.0, pytest-asyncio 1.5.0. 웹 틀로 Starlette를 고른 것은 3장부터 이미 쓰고 있어서입니다.
