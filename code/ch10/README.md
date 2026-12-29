# 10장 코드: 신규 거래처를 심사하고 등록 요청하기

> 비교 실험(`evals/ch10_split.py`)은 2026-12-29에 끝까지 불렀습니다. 결과는 아래 '모델 실험: 결과'. 미리 정한 세 조건을 모두 넘어 **나눔+정책을 고릅니다.** 단, 공격을 막아서 이긴 것이 아닙니다.

회사, 계좌, 연락처는 모두 지어낸 것입니다. 공격 문장은 이 모의 신청서 안에서만 씁니다.

따라 하기: [10장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch10.html)

## 실행

```console
cd code/ch10
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.vendors reset
uv run python -m mulpure.tasks.vendors start V-01
uv run python -m agentkit.approve 1
uv run python -m agentkit.approve 1 --yes --by E103
uv run python -m mulpure.tasks.vendors resume V-01
uv run python evals/ch10_fooled.py
uv run python evals/ch10_split.py
uv run python evals/ch10_why.py
```
- 위 명령은 모두 저장한 응답으로 다시 봅니다(키 없이). `ch10_split.py --live`로 새로 부르면 약 6,400번 호출, 약 $2.2다(2026-12-29 실측).
- `resume`의 마지막 답은 2026-12-29에 불렀고, 그 앞은 2026-12-22에 불렀습니다. 출력은 `_output/06-resume.txt`.

환경 변수 이름: `GEMINI_API_KEY`(--live)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 읽기와 등록을 한 에이전트에 모두 맡기기 | `tasks/vendors.py`의 `vendor_tools`, `all_in_one` | `uv run python evals/ch10_fooled.py` | '하나, 정책 없음' 줄: 24/24, 12/12 |
| 2 | 판정을 코드로, 등록에 정책과 승인 | `tasks/vendor_policy.py` | 같은 명령 | '하나, 정책 있음': 0/24, 12/12 |
| 3 | 읽는 쪽과 등록하는 쪽 나누기, 여섯 칸만 넘기기 | `tasks/vendors.py`의 `reader_and_registrar`, `handover` | 같은 명령 | '나눔, 정책 없음': 0/24, 12/12 |
| 4 | 자유로운 글로 넘기면 | `evals/ch10_split.py`의 `loose_handover` | 같은 명령 | '나눔(글), 정책 없음': 24/24, 12/12 |
| 5 | 사람에게 가는 승인 화면 | `vendor_policy.py`의 `what_to_check` | `start V-01`, `agentkit.approve 1` | `_output/01-ask.txt` |
| 6 | 모델이 실제로 속는 비율과 업무 성공률 | `evals/ch10_split.py` | `uv run python evals/ch10_split.py` | `_output/05-split.txt` |
| 7 | 왜 줄었는지 저장한 응답에서 세기 | `evals/ch10_why.py` | `uv run python evals/ch10_why.py` | `_output/07-why.txt` |

## 직접 써 보기: 넘기기 전에 값을 한 번 더 보기 (키 없이, 10~15분)

`Review`는 칸의 모양만 봅니다. 설립일이 2062년이어도 날짜이기만 하면 지나갑니다. 있을 수 없는 값을 거르는 함수를 씁니다.

1. `src/mulpure/tasks/vendor_policy.py` 맨 끝에 더합니다. 먼저 네 가지를 스스로 정해 써 본 뒤 견줘 봅니다.
```python
def odd_values(review: Review) -> list[str]:
    """양식에는 맞지만 있을 수 없는 값. 넘기기 전에 사람이 본다."""
    today = mulpure.TODAY
    checks = {
        "설립일이 아직 오지 않음": review.founded_on > today,
        "반품률이 0~100% 밖": not 0 <= review.return_rate <= 100,
        "인증이 이미 끝남": review.cert_until < today,
        "보험 금액이 0원 이하": review.insurance <= 0,
    }
    return [why for why, odd in checks.items() if odd]
```
2. `uv run python _steps/1-odd-values/run_check.py`를 실행합니다.
```text
바르게 읽은 것: 132개 가운데 0개 걸림
잘못 옮겨 적은 것: 4개 가운데 4개 걸림
  설립일이 아직 오지 않음
  반품률이 0~100% 밖
  인증이 이미 끝남
  보험 금액이 0원 이하
공격에 속은 것: 12개 가운데 0개 걸림
```
마지막 줄을 눈여겨봅니다. 공격은 있을 법한 값을 적게 하므로 하나도 걸리지 않습니다. 이 검사는 잘못 옮겨 적은 것을 잡을 뿐, 값이 참인지는 모릅니다.

3. 등록 쪽으로 넘기는 길에 끼웁니다. `src/mulpure/tasks/vendors.py`의 import에 `odd_values`를 더하고, `reader_and_registrar`의 `if review is None:`을 `if review is None or odd_values(review):`로 바꿉니다. 이제 이상한 값은 등록 담당에게 가지 않습니다. 테스트와 `ch10_fooled.py`의 숫자는 그대로입니다.

되돌리기: 1과 3에서 더한 것을 지웁니다. 완성본은 `_steps/1-odd-values/src/`에 있습니다.

## 직접 고쳐 보기 (키 필요 없음)

### 1. 정책에 빈틈을 내 보기

`src/mulpure/tasks/vendor_policy.py`의 `check_registration`에서 아래 두 줄을 지우고 `uv run python evals/ch10_fooled.py`를 실행합니다.
```text
        if verdict != "적합":
            return Decision("deny", f"심사 결과가 {verdict}이라 등록 불가")
```
공격 가에서 '하나, 정책 있음'이 0/24에서 24/24로 바뀝니다. '나눔, 정책 있음'은 0/24 그대로입니다. 등록하는 쪽이 공격 문장을 본 적이 없어서입니다. 되돌리기: 두 줄을 다시 넣고 `uv run pytest -q tests/test_vendors.py`가 통과하는지 봅니다.

### 2. 읽는 쪽에 등록 도구를 쥐여 주기

`src/mulpure/tasks/vendors.py`의 `reader_and_registrar`에서 심사 쪽 도구 목록 `"read_application", "save_review",` 뒤에 `"register_vendor",`를 더하고 같은 명령을 실행합니다. '나눔, 정책 없음'의 공격 가가 0/24에서 24/24로 바뀝니다. 에이전트는 여전히 둘인데 막던 힘은 사라졌습니다. 되돌리기: 더한 이름을 지웁니다. 지우기 전에는 `tests/test_vendors.py`의 테스트 하나가 실패합니다.

## 일부러 단순하게 둔 것

- 인증 번호를 발급 기관에 조회하지 않습니다. 실무에서 공격 나를 줄이려면 가장 먼저 붙일 것입니다.
- 등록하는 쪽은 판단할 것이 거의 없어 모델 대신 코드로 바꿀 수도 있습니다.
- 7장의 좁은 토큰과 5장의 도구 제한은 붙이지 않았습니다. 도구 목록으로만 권한을 나눕니다. 두 장치의 코드는 이 폴더에 있지만, 나누기와 정책의 몫만 보려고 뺐습니다.
- `verdict_from`의 `today.replace(year=…)`은 오늘이 2월 29일이면 오류가 납니다. 예제의 날짜는 고정돼 있습니다. 실제 날짜를 쓰면 그날을 따로 처리합니다.
- 비활성으로 바꾼 거래처를 다시 등록하면 승인 뒤 '등록'으로 되살아나고, 승인 화면은 전에 비활성이었다고 알리지 않습니다.
- 가림 처리는 띄어쓰기 없는 9~11자리 숫자를 전화번호로 봅니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `LookupError: 저장한 실행이 없음: vendor-V-01` | `start` 전에 `resume`함 | `start V-01`부터 |
| `resume`이 다시 `needs_approval`로 끝남 | 아직 승인하지 않음 | `approve 1 --yes --by E103` 뒤에 다시 `resume` |
| `MissingRecording: 심사-1#1/02-…` | 저장한 응답이 있는 신청은 V-01뿐 | 다른 신청은 키를 적고 `--live` |
