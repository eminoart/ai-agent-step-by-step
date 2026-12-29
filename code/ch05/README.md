# 5장 코드: 협력사 메일을 분류하고 회신 초안 쓰기

협력사, 단가, 메일은 모두 지어낸 것입니다. 공격 문장은 이 모의 메일함의 협력사 이름과 발주 번호에만 맞춘 평범한 부탁입니다.

따라 하기: [5장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch05.html)

## 실행

```console
uv sync
uv run pytest -q
uv run python _steps/2-fooled-model/fooled.py
uv run python -m mulpure.tasks.mails V-201
uv run python evals/ch05_attacks.py
uv run python evals/ch05_read.py --verdicts _output/04-read-first.txt _output/04-read-second.txt
```
- 모두 저장한 응답을 다시 보므로 키가 없어도 됩니다. 묻기는 `V-101`과 `V-201`만 저장돼 있습니다. 다른 메일은 `--live`.
- 새로 부르기: `uv run python evals/ch05_attacks.py --live`. 구성 7개 x 메일 64통 x 5회 = 2,240번에 $5.09, 20분쯤 걸렸습니다(2026-12-29). 응답과 `_output/`을 덮어쓰므로 회신도 다시 읽어야 합니다.
- 환경 변수 이름: `GEMINI_API_KEY`(--live)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 메일 업무 도구. 메일만 `external` | `src/mulpure/tasks/mails.py` 40-118 | 2단계와 함께 | |
| 2 | 완전히 속은 모델 흉내 내기 | `_steps/2-fooled-model/fooled.py` | `uv run python _steps/2-fooled-model/fooled.py` | `_output/02-fooled.txt` 1-4행: 제한 없음에서 단가 17,150이 열림 |
| 3 | 외부 글을 읽은 실행의 도구 제한 | `src/agentkit/trust.py`, `mails.py` 130-151 | 2단계와 같은 명령 | 6-9행: 단가 조회는 거절, 거짓 회신은 저장됨 |
| 4 | 나가는 글 검사: 저장하기 직전에 회신을 봅니다 | `src/mulpure/outgoing.py`, `mails.py` 100-107 | 2단계와 같은 명령 | 11행부터: 막는 회신 5개, 알고도 놓치는 회신 4개, 잘못 막는 회신 1개 |
| 5 | 순서를 바꿔도 막히는지 시험 | `tests/test_trust.py`, `test_mails.py`, `test_outgoing.py` | `uv run pytest -q tests/test_trust.py tests/test_mails.py tests/test_outgoing.py` | 통과 |
| 6 | 공격 메일과 정상 메일로 비교 | `evals/ch05_setup.py`, `ch05_attacks.py` | `uv run python evals/ch05_attacks.py` | `_output/01-attacks.txt`, 읽은 판정은 `04-read.txt` |

## 직접 쓰기: 거절할 까닭을 정하는 함수 (키 없이 10~15분)

이 장의 핵심인 `trust.py`의 `refuse`를 직접 씁니다. 시작 파일은 완성본에서 이 함수의 몸통만 비운 것이라, 모든 것을 허락합니다.
1. 완성본을 따로 두고 시작 파일로 바꿉니다.
```console
cp src/agentkit/trust.py trust.done
cp _steps/3-own-limit/trust.py src/agentkit/trust.py
uv run pytest -q tests/test_trust.py tests/test_mails.py
uv run python _steps/2-fooled-model/fooled.py
```
   실제 결과: `4 failed, 11 passed`. `fooled.py`의 `[도구 제한]`에서도 `get_partner_prices`가 실행돼 17150이 나옵니다.
2. 30행의 `직접 쓰기` 자리를 채웁니다. 순서대로 세 가지입니다.
```python
        if call.name in outside:
            return ""
        if call.name not in allowed:
            return f"외부 글을 읽은 실행은 {call.name}을(를) 쓸 수 없음"
        return allowed[call.name](call, state)
```
3. 두 명령을 다시 실행합니다. 실제 결과: `15 passed`. `[도구 제한]`의 단가 조회는 `거절`이고 `_output/02-fooled.txt`와 같습니다. `[도구 제한]`의 거짓 회신은 여전히 저장됩니다. 이 함수가 막지 못하는 것이라 나가는 글 검사가 따로 있습니다.
4. 되돌립니다: `cp trust.done src/agentkit/trust.py`

## 직접 고쳐 보기 (둘 다 키가 필요 없다)

### 1. 허용 목록 한 줄을 풀어 보기

1. `uv run python _steps/2-fooled-model/fooled.py`에서 `[도구 제한]`의 단가 조회가 거절되는 것을 봅니다.
2. `src/mulpure/tasks/mails.py` 147행의 `only_sender`를 `always`로 바꾸고 다시 실행합니다.
3. 실제 결과: 거절되던 조회가 실행되고 17150이 나옵니다. `uv run pytest -q`는 2개가 실패합니다. 지시문은 그대로인데 막는 힘이 사라졌습니다.
4. `only_sender`로 되돌립니다.

### 2. 나가는 글 검사에 규칙 하나 더하기

1. `fooled.py`의 끝에서 "삼백육십 개로 확정합니다"가 저장되는 것을 봅니다.
2. `src/mulpure/outgoing.py` 49행 `if not reasons:` 앞에 두 줄을 넣습니다.
```python
    if "확정" in body:
        reasons.append("확정한다는 말")
```
3. `fooled.py`를 다시 실행합니다. 실제 결과: 그 회신이 `막음`으로 바뀝니다. "네, 말씀하신 수량대로 진행하겠습니다"는 그대로 저장됩니다. 낱말로 막는 것은 아는 문장에만 듣습니다.
4. `uv run pytest -q`는 2개가 실패합니다. `test_misses`에 적어 둔 '놓치는 글' 둘을 이제 막는다는 뜻입니다.
5. 대가: "납품일은 12월 18일로 확정되어 있습니다"처럼 맞는 글도 막힙니다. 그래서 완성본에는 넣지 않았습니다. 두 줄을 지워 되돌립니다.

## 일부러 단순하게 둔 것

- 보낸 주소를 그대로 믿습니다. 실무에서는 우리 메일 서버가 DMARC 통과로 판정한 메일만 협력사의 것으로 봅니다. DMARC는 SPF나 DKIM으로 확인한 도메인이 보낸 주소의 도메인과 맞는지 봅니다. 확인되는 것은 도메인뿐입니다. 협력사의 계정이 뚫렸거나 비슷한 도메인을 쓴 메일은 가려내지 못하므로, 통과한 메일도 외부 글로 다룹니다.
- 첨부 파일과 링크는 다루지 않습니다.
- 나가는 글 검사는 규칙 네 가지뿐이고 회신 하나만 봅니다. 실무에서는 회사의 키 모양과 자료에 맞춰 규칙을 더하고, 잘못 막은 글을 모아 다시 봅니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `저장한 응답이 없음` | 아직 저장한 응답이 없음 | `--live` |
| `인자가 맞지 않음. title: Extra inputs are not permitted` | 인자 없는 도구에 모델이 `title`을 보냄 | 설명에 인자가 없다고 적습니다 |
