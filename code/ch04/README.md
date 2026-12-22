# 4장 코드: 고객 문의에 답장 초안 쓰기

>
> 남은 일: ① `uv run python evals/ch04_context.py --live > _output/02-context.txt`(300번, 약 $0.9) ② `uv run python _steps/5-lost-request/lost_request.py > _output/06-lost-request.txt` ③ `evals/ch04_read.py`로 초안을 읽어 채점 확인(아래 '초안을 읽는 순서') ④ 이 README의 표와 `delegation.toml`(4장, 5장)

문의, 고객, 답장 규칙은 모두 지어낸 것입니다. 실제 회사의 취소·반품 규정이나 법과 다릅니다.

> 아직 실행되지 않는 명령: `_steps/5-lost-request/lost_request.py`, `evals/ch04_context.py`. 실험을 다시 재고 있어 저장한 응답이 없습니다. 끝나면 올립니다.

따라 하기: [4장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch04.html)

## 실행

```console
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.inquiries Q-102
uv run python evals/ch04_tools.py
uv run python evals/ch04_judged.py
uv run python evals/ch04_context.py
```
- 다시 보기로 묻는 명령은 `Q-102`만 저장돼 있습니다. 다른 문의는 `--live`. 지금은 마지막 줄(`ch04_context.py`)도 `--live`가 있어야 합니다.
- `--live` 비용(2026-12-22): `ch04_tools.py` 약 $0.89(300번), `ch04_judged.py` 약 $0.75(390번), `ch04_context.py` 약 $0.87(300번).
- 환경 변수 이름: `GEMINI_API_KEY`(--live)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | API를 옮긴 도구 15개와 업무 단위 4개를 나란히 보기 | `evals/ch04_setup.py` 26-166, `_steps/1-tool-lists/` | `uv run python _steps/1-tool-lists/compare_lists.py` | `_output/04-tool-lists.txt`: 설명 4,354자 / 1,210자 |
| 2 | 업무 단위 도구 만들기 | `src/mulpure/tasks/inquiries.py` 59-77, 129-195 | 3단계와 함께 | |
| 3 | 오류에 고칠 방법 적기, 도구만 불러 보기 | `inquiries.py` 137-138, 152-162, 177-192 | `uv run python _steps/3-call-tools/call_tools.py` | `_output/07-call-tools.txt` |
| 4 | 초안 쓰기. 오류를 읽고 주문을 다시 찾는 장면 | `inquiries.py` 215-243 | `uv run python -m mulpure.tasks.inquiries Q-102` | `_output/05-ask.txt` |
| 5 | 세 구성 비교 | `evals/ch04_tools.py` | `uv run python evals/ch04_tools.py` | `_output/01-tools.txt` |
| 6 | 틀린 초안을 읽고 도구 결과 고치기 | `inquiries.py` 90-114 | `uv run python evals/ch04_judged.py` | `_output/03-judged.txt` |
| 7 | 요약이 부탁을 지우는 장면 | `src/agentkit/context.py` 78-91, `_steps/5-lost-request/` | `uv run python _steps/5-lost-request/lost_request.py` | `_output/06-lost-request.txt` |
| 8 | 지우기, 요약, 부탁 고정 비교 | `context.py` 58-147 | `uv run python evals/ch04_context.py` | `_output/02-context.txt` |

초안 원문은 `_output/ch04-*-drafts.jsonl`에 실행마다 한 줄씩 있습니다(차트와 인용의 원자료).

## 직접 쓰기: 도구가 돌려줄 내용 (키 없이 10~15분)

모델에게 맡기던 두 판단을 코드로 옮깁니다. 시작 파일은 완성본에서 그 다섯 줄만 비운 것입니다.
1. 완성본을 따로 두고 시작 파일로 바꿉니다.
```console
cp src/mulpure/tasks/inquiries.py inquiries.done
cp _steps/6-own-tool/inquiries.py src/mulpure/tasks/inquiries.py
uv run pytest -q tests/test_inquiries.py
```
   실제 결과: `3 failed, 14 passed`. `test_code_decides_deadline` 2개와 `test_linked_rule_comes_together`다.
2. `inquiries.py`의 97행과 109행 `직접 쓰기` 자리를 채웁니다. 아래는 답의 하나입니다(완성본과 다르게 썼지만 결과가 같습니다).
```python
    # 97행. memo_change의 return "" 대신
    limit = datetime.combine(expected_on - timedelta(days=1), time(18))
    day = f"{limit.month}월 {limit.day}일 18시"
    if mulpure.NOW <= limit:
        return day + "까지 가능"
    return day + "에 끝나 지금은 불가"
```
```python
        # 109행. find_rules의 pass 대신
        text = " ".join(rule["text"] for rule in found)
        for rule in rows:
            if rule["rule_id"] in text and rule not in found:
                found.append(rule)
```
3. 테스트를 다시 돌립니다. 실제 결과: `17 passed`.
4. `uv run python _steps/3-call-tools/call_tools.py`로 모델이 받을 글을 봅니다. 채우기 전에는 `"memo_change": ""`이고 규칙이 R-03 하나였습니다. 채운 뒤에는 `"12월 15일 18시까지 가능"`과 R-04(배송비 6,000원)가 나옵니다. `_output/07-call-tools.txt`와 같습니다.
5. 되돌립니다: `mv inquiries.done src/mulpure/tasks/inquiries.py`

- 테스트가 통과해도 돌려주는 글이 완성본과 한 글자라도 다르면(예: "끝나서") `Q-102` 다시 보기는 `MissingRecording`입니다. 모델에게 가는 요청이 달라졌기 때문입니다. 되돌리면 다시 됩니다.

## 틀린 초안 읽기 (키 없이)

`evals/ch04_tools.py`가 실행마다 한 줄씩 남긴 초안에서 고릅니다.
```console
uv run python evals/ch04_tools.py
grep 'Q-105.*"passed": false' _output/ch04-tools-drafts.jsonl | tail -1
```
실제 출력(앞뒤를 줄임):
```text
{"config": "업무 단위 + 오류 메시지", "task_id": "Q-105", "trial": 5, "passed": false, … "missing": ["배송비"], … "draft": "고객님, 주문하신 극세사 밀대 걸레(주문번호: MO-26009)는 현재 배송중 상태로 확인됩니다.\n배송중인 상품은 바로 취소할 수 없으며, 상품을 받으신 후 반품 규칙에 따라 접수해 주셔야 합니다.\n출고된 상품은 회사가 회수할 예정이며, 고객님께서 따로 하실 일은 없습니다.\n\n감사합니다. 물푸레살림 고객지원팀 드림"}
```
- 이 파일에서 Q-105는 세 구성 모두 다섯 번씩, 15줄이 나옵니다.
- **도구 결과를 고친 구성은 이 파일에 없습니다.** `evals/ch04_judged.py`가 만드는 `_output/ch04-judged-drafts.jsonl`에 있습니다. 다섯 번 가운데 한 번만 실패해 한 줄이 나옵니다.
```console
grep '도구 결과를 고침.*Q-105.*"passed": false' _output/ch04-judged-drafts.jsonl
```
```text
{"config": "도구 결과를 고침", "task_id": "Q-105", "trial": 1, "passed": false, … "missing": ["배송비"], … "draft": "고객님, 주문하신 '극세사 밀대 걸레'는 현재 배송중 상태로 확인됩니다. 배송중인 상품은 바로 취소할 수 없으며, 상품을 받으신 후에 반품으로 접수해 주셔야 합니다. 상품을 수령하신 후 반품 접수를 부탁드립니다. 감사합니다."}
```

## 직접 고쳐 보기 (둘 다 키가 필요 없다)

### 1. 코드가 하던 판단을 모델에게 돌려주기

1. `uv run python _steps/3-call-tools/call_tools.py`를 실행해 `memo_change`와 규칙 두 개(R-03, R-04)를 확인합니다.
2. `src/mulpure/tasks/inquiries.py` 122행의 `judged: bool = True`를 `judged: bool = False`로 바꾸고 다시 실행합니다.
3. 실제 결과: `memo_change`가 사라지고 규칙은 R-03 하나만 옵니다. 모델은 "반품 규칙(R-04)"이라는 말만 보고 배송비를 모릅니다. 이 상태로 잰 값이 위 표의 '고치기 전'(새 과제 9/30)입니다. `uv run pytest -q`는 3개가 실패합니다.
4. `True`로 되돌리고 테스트가 모두 통과하는지 봅니다.

### 2. 채점기를 느슨하게 하면 순위가 바뀐다

1. `evals/ch04_setup.py` 210행 `return all(found.values()) and not wrong, …`에서 `and not wrong`을 지웁니다.
2. `uv run python evals/ch04_tools.py`. 저장한 응답을 다시 채점할 뿐이라 돈이 들지 않습니다.
3. 실제 결과: 90%, 86%, 91%가 94%, 91%, 93%로 바뀌어 API 그대로가 1등이 됩니다. 초안은 한 글자도 바뀌지 않았습니다. 새로 통과한 11개는 남은 기한을 지났다고 하거나 틀린 주문 번호를 그대로 적은 초안 같은 것입니다.
   업무 단위 - API 그대로의 95% 구간은 -8~+1이라 이때도 구분하지 못합니다. 같은 상태로 `evals/ch04_judged.py`를 실행하면 지시문 쪽 95%, 도구 쪽 94%로 순서가 바뀝니다.
4. 지운 말을 되돌리고 다시 실행하면 원래 값이 나옵니다.

## 일부러 단순하게 둔 것

- 초안함은 저장을 확정하고 만든 때를 남깁니다. 묻기 명령은 메모리 데이터베이스를 쓰므로 끝나면 사라집니다. 실무에서는 모델, 읽은 사람, 보낸 글도 함께 남깁니다.
- 근거 번호가 실제로 있는지만 봅니다. 근거가 그 문장을 뒷받침하는지는 보지 않습니다.
- `call_tools.py`는 도구를 바로 부르므로 가림 처리를 거치지 않습니다. 에이전트가 쓸 때는 `with_redaction`을 지납니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| 상태가 `repeated_call`로 끝남 | 지운 결과를 모델이 다시 조회함 | 남길 개수를 늘리거나 지우지 않습니다 |
| 상태가 `empty_reply`인데 초안은 저장됨 | 저장한 뒤 모델이 빈 답을 보냄 | 초안함에 남은 것으로 판정합니다 |
| `MissingRecording` | 도구 설명이나 결과를 고치고 다시 보기 | `--live` |
