# 2장 코드: 규정을 찾아 답하고 성공률 재기

규정과 직원은 모두 지어낸 것입니다. 실제 법이나 회사 규정과 다릅니다.

따라 하기: [2장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch02.html)

## 실행

```console
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.rules E103 "할머니가 돌아가셨어요. 휴가 며칠 쓸 수 있어요?"
uv run python evals/ch02_rules.py
```
실행은 `code/ch02`에서 합니다. 키는 `code/.env` 하나에 적으면 모든 장이 읽습니다. 장 폴더에 `.env`가 따로 있으면 그것을 먼저 읽습니다.

묻기 명령의 `--live`는 답을 보여 주기만 하고 저장하지 않습니다. `recordings/`를 바꾸는 것은 `evals/ch02_rules.py --live`뿐입니다. 전체를 새로 부르면 300번 실행, 약 $0.43, 2분쯤 걸렸습니다(2026-12-22). 책의 숫자를 다시 보려면 `recordings/`를 먼저 복사해 둡니다. `--live` 실험은 응답을 받는 대로 `recordings/이름.part`에 적습니다. 도중에 멈춰도 원래 응답 파일은 그대로입니다. 같은 명령을 다시 실행하면 받은 응답은 건너뛰고 이어 갑니다. 끝까지 가면 정식 파일로 바뀝니다. 처음부터 다시 부르려면 `.part` 파일을 지웁니다.

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 규정 도구 세 개와 지시문 두 벌 | `src/mulpure/tasks/rules.py` | `uv run python -m mulpure.tasks.rules E103 "…"` | `_output/01-ask.txt` |
| 2 | 한 번씩 실행하고 답만 채점 | `_steps/2-answer-only/evals/ch02_answer_only.py` | 그 파일을 실행 | `_output/03-answer-only.txt`: 27/30 |
| 3 | 반복 실행, 과제 단위 구간, 짝지은 차이 | `src/agentkit/evals.py:50-114` | `uv run python evals/ch02_rules.py` | `_output/02-rules.txt` 첫 부분 |
| 4 | 규정을 열었는지 보기 | `rules.py:122-128`, `evals/ch02_rules.py:24-53` | 위와 같음 | "규정을 열지 않고 맞힌 실행" |
| 5 | 적게 쟀다면 어땠을지 보기 | `evals/ch02_rules.py:56-78` | 위와 같음 | 시도별 개수, 과제 5개·10개 표본 |
| 6 | 95% 구간이 정말 95%인지 보기 | `evals/ch02_coverage.py` | `uv run python evals/ch02_coverage.py`(`ch02_rules.py` 다음에) | `_output/04-coverage.txt` |

과제별 표와 차트의 원자료는 `_output/ch02-scores.jsonl`(실행 하나가 한 줄).

## 직접 써 보기: 내 과제 한 줄 (키 없이)

1. `evals/mine.jsonl`을 새로 만들고 한 줄을 씁니다. 자기 업무의 문의로 바꿔도 됩니다. `sample`은 모델이 이렇게 답하면 맞다고 볼 답을 내가 적은 것입니다.
```json
{"id": "my01", "employee_id": "E105", "question": "아내가 출산했어요. 휴가 며칠 써요?", "expect": 20, "needs": ["HR-06"], "sample": "배우자 출산휴가는 20일입니다.\n결론: 20일"}
```
2. `uv run python evals/ch02_my_task.py`를 실행합니다. 모델은 부르지 않습니다.
```text
my01: 정답 20, 읽은 값 20.0, 맞음
  없는 규정: 없음
```
3. `sample`의 `결론: 20일`을 `결론: 스무 날`로 바꾸고 다시 실행하면 `읽은 값 '스무 날', 틀림`이 나옵니다. 채점기가 모르는 표현입니다. 채점기를 고칠지, 지시문에서 숫자로 적게 할지 과제를 돌리기 전에 정합니다.

책의 과제 파일 `evals/rules.jsonl`에는 더하지 않습니다. 저장한 응답이 없는 과제라 다시 보기가 `MissingRecording`으로 멈추고, 과제 수를 보는 테스트도 실패합니다. 이 확인은 채점기가 답을 읽는지만 봅니다. 모델이 맞히는지는 `--live`로 재야 압니다. 되돌리기: `evals/mine.jsonl`을 지웁니다.

## 직접 고쳐 보기 (키 없이)

- **첫 채점으로 되돌려 보기.** `src/mulpure/tasks/rules.py`의 `read_conclusion` 마지막 줄을 `return value`로 바꾸고 `uv run python evals/ch02_rules.py`를 실행합니다. 저장한 응답은 같은데 성공률이 87%와 98%에서 80%와 89%로 떨어집니다. `_output/ch02-scores.jsonl`에서 `"passed": false`인 줄을 읽으면 "대상 아님"이라고 맞게 답한 것이 보입니다. 원래 줄 `return "불가" if value == "대상 아님" else value`로 되돌리고 다시 실행해 87%와 98%를 확인합니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| 맞는 답이 실패로 나옴 | 채점기가 같은 뜻의 다른 표현을 모름 | 실패한 답을 읽고 채점기를 고친 뒤 다시 채점합니다 |
| `MissingRecording` | 지시문을 한 글자라도 고치고 다시 보기 | `--live` |
