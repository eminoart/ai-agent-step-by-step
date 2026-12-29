# 9장 코드: 경비 정산을 하나와 여럿으로 대조하기

직원, 가게, 영수증, 카드 번호는 모두 지어낸 것입니다.

따라 하기: [9장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch09.html)

## 실행

```console
cd code/ch09
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.expenses reset
uv run python -m mulpure.tasks.expenses start P03 --config 하나+검토 --no-code
uv run python -m mulpure.tasks.expenses start P03
uv run python -m mulpure.tasks.expenses show P03
uv run python -m mulpure.tasks.expenses confirm P03 --by 정재무
uv run python _steps/1-by-person/by_person.py
uv run python evals/ch09_team.py
uv run python evals/ch09_handoff.py
uv run python evals/ch09_code.py
uv run python evals/ch09_code.py --full
uv run python evals/ch09_confirm.py
uv run python evals/ch09_why.py
uv run python evals/ch09_limits.py
```
- `start`만 모델에 맡깁니다. 기본값은 새 실험에서 고른 구성입니다(조율+작업자, 셈은 코드). 모델의 판정을 그대로 보려면 `--no-code`를 붙입니다.
- `confirm`은 모델을 부르지 않습니다. 담당자가 `show`로 판정을 본 뒤에 칩니다. 확정한 묶음은 다시 `start`해도 바뀌지 않고, `reset`해야 처음으로 돌아갑니다(실습용).
- 모두 저장한 응답을 다시 보므로 키가 필요 없습니다. 묻기 명령은 P03만 저장돼 있습니다. `작성+검토자`와 다른 묶음은 `--live`를 붙입니다(답을 저장하지 않음).
- `ch09_confirm.py`의 다시 보기는 35~40초 걸립니다. 표와 판정이 먼저 나오고, 보조 비교를 계산하는 동안 "보조 비교를 계산합니입니다(1분쯤)"라고 알립니다. `ch09_why.py`와 `ch09_limits.py`는 20초쯤입니다.
- `ch09_team.py --live`는 $9.18이 들고 11분쯤 걸렸습니다(2026-12-22).

### 실험 상태 (2026-12-29)

| 실험 | 상태 | 남은 일 |
|---|---|---|
| `ch09_team.py` 첫 실험 | 완료(B01~B24 x 5회) | 없음 |
| `ch09_code.py`, `ch09_handoff.py` | 완료. 첫 실험의 응답을 다시 봄 | 없음 |
| **`ch09_confirm.py` 새 실험** | **완료**(C01~C48 x 5회, 2026-12-29). 판정 "나눈 구성을 고른다". 부른 횟수 약 7,500번, 약 $11.4 | 없음. 다시 보기는 `--live` 없이 |
| `ch09_instead.py` 하나 세 번, 코드가 견줄 항목을 보여 줌 | **본 실험은 하지 않기로 함**(고르는 데 필요하지 않음). 시험용 8개 x 2회만 있음 | 없음 |

장의 결론과 고른 구성은 새 실험에서 나왔습니다. 첫 실험은 코드 규칙 한 줄이 결론을 바꿀 수 있던 사례로 남깁니다.

환경 변수 이름: `GEMINI_API_KEY`(--live)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 실수하지 않는 작업자도 사람별로 나누면 중복을 못 봅니다 | `_steps/1-by-person/by_person.py` | 그 파일을 실행 | `_output/05-by-person.txt`: 중복 청구 24개 가운데 0개 |
| 2 | 도구와 에이전트 하나 | `src/mulpure/tasks/expenses.py` | `… expenses start P03 --config 하나` | 판정 6줄 |
| 3 | 한 예산을 나눠 쓰는 팀 | `src/agentkit/team.py` | `uv run pytest -q tests/test_team.py` | 통과 |
| 4 | 검토, 조율+작업자, 검토자 구성 | `tasks/expenses.py` | `… expenses start P03` | `_output/01-ask.txt` |
| 5 | 고르는 기준을 먼저 적고 비교 | `evals/ch09_setup.py`, `ch09_team.py` | `uv run python evals/ch09_team.py` | `_output/02-team.txt` |
| 6 | 나누며 잃은 것 | `evals/ch09_handoff.py` | 그 파일을 실행 | `_output/06-handoff.txt` |
| 7 | 셈과 비교를 코드로 옮기기 | `evals/first_rules.py`, `evals/ch09_code.py` | `uv run python evals/ch09_code.py` | `_output/04-code.txt` |
| 8 | 빠졌던 규칙을 채우면 첫 결과가 어떻게 달라지나 | `expense_rules.py`의 `by_reading`, `evals/first_rules.py` | `… ch09_code.py --full` | `_output/07-code-full.txt` |
| 9 | 기준을 못 박고 새 묶음으로 다시 재기 | `evals/ch09_confirm.py` | `uv run python evals/ch09_confirm.py` | `_output/08-confirm.txt` |
| 10 | 제안을 사람이 보고 확정하기 | `tasks/expenses.py`의 `confirm`, `schema/ch09_expenses.sql`의 트리거 | `… expenses show P03`, `… expenses confirm P03 --by 정재무` | `_output/01-ask.txt`의 뒷부분: 확정한 묶음은 다시 대조하지 않음 |

## 직접 써 보기: 새 규정을 코드 한 함수로 (키 없이, 10~15분)

재무팀이 규정을 하나 더했다고 하자(이 실습에서만 쓰는 규정). "**출장이 아닌 직원이 주말에 쓴 식대와 회식은 담당자가 한 번 더 봅니다.**" 날짜와 분류만 보면 되니 지시문이 아니라 코드에 적습니다.

1. `src/mulpure/expense_rules.py`의 `from collections.abc import Sequence` 아래에 `from datetime import date`를 더하고, 파일 맨 끝에 함수를 씁니다. 먼저 이름과 설명만 보고 직접 써 본 뒤 견줘 봅니다.
```python
def weekend_meals(rows: Sequence[dict]) -> list[str]:
    """출장이 아닌 주말의 식대와 회식. 재무 담당자가 한 번 더 본다."""
    found = []
    for row in rows:
        day = date.fromisoformat(row["charged_on"])
        if day.weekday() < 5:  # 월요일이 0, 금요일이 4
            continue
        if row["category"] in ("식대", "회식") and not row["on_trip"]:
            found.append(row["charge_id"])
    return found
```
`on_trip`은 그날이 신청한 출장 안이면 1, 아니면 0입니다(`ON_TRIP`이 붙여 줍니다).

2. `uv run python _steps/2-weekend/run_rule.py B13`을 실행합니다.
```text
B13: 항목 30개 가운데 3개를 다시 봄
  B13-04 2026-11-21 식대
  B13-23 2026-11-21 식대
  B13-28 2026-11-14 식대
묶음 24개를 모두 합치면 54개
```
3. 숫자가 다르면 조건을 봅니다. `on_trip`을 빼먹으면 B13은 5개, 모두는 63개가 나옵니다. 출장 간 직원의 주말 식사까지 걸린 것입니다.

모델에 보내는 글은 바뀌지 않으므로 저장한 응답과 `ch09_code.py`의 숫자, 테스트가 그대로입니다. 되돌리지 않아도 되고, 지우려면 함수와 import 한 줄을 지웁니다. 완성본은 `_steps/2-weekend/src/`에 있습니다.

## 직접 고쳐 보기 (키 필요 없음)

### 1. 예산을 줄이면 무엇이 먼저 멈추나

`evals/ch09_setup.py`의 `MAX_TOKENS`에서 `30: 400_000`을 `30: 100_000`으로 바꾸고 `uv run python evals/ch09_team.py`를 실행합니다.

| '모두'에서 볼 값 | 책 | 고친 뒤 |
|---|---|---|
| 조율+작업자, 끝까지 가지 못한 실행 | 0번 | 59번 |
| 조율+작업자 성공 | 48% | 48% |
| 하나+검토, 끝까지 가지 못한 실행 | 0번 | 4번 |
| 조율+작업자의 비용(하나+검토의 몇 배) | 2.0배 | 1.8배 |

절반 가까이 도중에 멈췄는데 성공률은 그대로입니다. 멈춘 59번 모두 항목별 판정은 이미 기록된 뒤였습니다. 31번은 마지막 검토 도중에, 28번은 검토에 들어가기 전에 멈췄습니다. 더 쓴 토큰이 성공률을 올리지 못했다는 뜻입니다. 되돌리기: 숫자를 `400_000`으로.

### 2. 결론을 바꿀 수 있던 두 줄을 빼 보기

`src/mulpure/expense_rules.py`의 아래 두 줄을 지우고 `uv run python evals/ch09_code.py --full`을 실행합니다.
```text
    if row["verdict"] == "출장 밖" and row["category"] not in TRIP_ONLY:
        return "정상"
```
| '모두'에서 볼 값 (셈은 코드) | 책 | 고친 뒤 |
|---|---|---|
| 조율+작업자 성공 | 88% | 73% |
| 하나+검토 성공 | 76% | 76% |
| 하나+검토와의 차이 | +12%포인트 | -2%포인트 |

모델의 답은 한 글자도 바뀌지 않았습니다. 달라진 것은 우리 코드 두 줄입니다. `uv run pytest -q tests/test_expense_rules.py`는 2개가 실패합니다. 되돌리기: 두 줄을 다시 넣으면 테스트가 통과합니다.

## 일부러 단순하게 둔 것

- 승인은 6장의 승인함 대신 묶음 단위 확정(`confirm`)으로 두었습니다. 판정은 제안으로만 저장되고 `confirmed_by`는 사람만 채웁니다. `--by`의 이름이 본인인지는 확인하지 않습니다. 실무에서는 로그인한 사람을 씁니다.
- `show`로 본 뒤 `confirm`하기 전에 누가 `start`를 다시 하면, 보지 않은 판정을 확정하게 됩니다. 실무에서는 6장처럼 본 내용의 지문을 함께 확정합니다.
- 확정은 바꿀 수 없습니다. 취소하고 다시 확정한 내력이 필요하면 확정을 따로 표에 더하기만 합니다.
- `assign`은 모든 항목이 한 번씩 들어 있는지 확인하지 않습니다. 실험에서 빈 목록과 겹친 목록이 있었습니다. 지금 고치면 저장한 응답이 맞지 않아 그대로 두었습니다.
- 중복 청구는 한 묶음 안에서만 찾습니다. 실무에서는 이미 확정한 지난 경비와도 견줍니다.
- 카드 번호는 도구가 뒤 네 자리만 남깁니다. 사번은 모델 회사로 나갑니다.
- 저장한 응답이 크입니다(`recordings/ch09-team.jsonl` 11MB, `ch09-confirm.jsonl` 12.7MB).

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `MissingRecording: … 요청이 저장할 때와 다름` | 지시문이나 도구를 고친 뒤 다시 보기를 함 | 되돌리거나 `--live` |
| `MissingRecording: 저장한 응답이 없음: recordings/ch09-instead.jsonl` | 본 실험을 하지 않음 | `--pilot`을 붙입니다 |
| `하지 않음: 이미 확정한 묶음` | 확정한 묶음을 다시 대조하거나 확정함 | 실습이면 `expenses reset` |
| `하지 않음: 판정이 없는 항목 …개. 확정하지 않음` | `start` 전이거나 기록이 모자람 | `start`를 다시 하고 `show`로 봅니다 |
| `402 … prepayment credits are depleted` | 선불 크레딧이 떨어짐 | 충전 뒤 같은 명령을 다시 실행. 받은 응답은 `.part`에 있어 이어 갑니다 |
