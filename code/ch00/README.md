# 0장 코드: 모의 시스템과 응답 저장

따라 하기: [0장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch00.html)

## 실행

```console
uv sync
uv run python -m agentkit.check
uv run pytest -q
uv run python evals/ch00_replay.py
```
- 여기까지는 키가 없어도 됩니다. 저장한 응답을 읽습니다.
- 새로 부르려면 `cp .env.example ../.env`로 `code/.env`를 만들어 `GEMINI_API_KEY`를 적고 `--live`를 붙입니다. 모든 장이 이 파일 하나를 읽습니다. 장 폴더에 `.env`가 따로 있으면 그것을 먼저 읽습니다. 확인 명령과 `evals/`의 `--live`는 끝까지 실행됐을 때만 `recordings/`의 파일을 바꿉니다. 확인 명령은 늘 같은 질문을 쓰므로 새로 저장해도 다시 보기가 됩니다. 책의 숫자를 다시 보려면 `recordings/`를 먼저 복사해 둡니다.
- `--live` 실험은 응답을 받는 대로 `recordings/이름.part`에 적습니다. 도중에 멈춰도 원래 응답 파일은 그대로입니다. 같은 명령을 다시 실행하면 받은 응답은 건너뛰고 이어 갑니다. 끝까지 가면 정식 파일로 바뀝니다. 처음부터 다시 부르려면 `.part` 파일을 지웁니다.
- `AGENT_MODEL`에는 `llm.py`의 `PRICES`에 가격이 있는 모델만 적을 수 있습니다. 없으면 부르기 전에 멈춥니다.

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 모델 회사와 상관없는 요청·응답 모양 정하기 | `src/agentkit/llm.py:21-85` | 없음 | 없음 |
| 2 | Gemini 형식으로 바꾸고 `store=False`로 부르기 | `src/agentkit/llm.py:95-205` | 없음 | 없음 |
| 3 | 응답을 저장하고 다시 보기. 이름에 시도 번호를 뺀 상태는 `_steps/2-key-without-trial/`(아래 설명) | `src/agentkit/recorder.py:97-125` | 없음 | 없음 |
| 4 | 되돌릴 수 있는 모의 데이터베이스 | `src/mulpure/db.py`, `schema/ch00_stock.sql`, `data/*.csv` | 없음 | 없음 |
| 5 | 설치 확인 | `src/agentkit/check.py` | `uv run python -m agentkit.check` | `_output/02-check-replay.txt`(`--live`는 01) |
| 6 | 새로 부르기와 다시 보기 비교, 시도 번호를 뺀 실패 | `evals/ch00_replay.py` | `uv run python evals/ch00_replay.py` | `_output/03-replay.txt` |
| 7 | 온도와 시드 시험(키 필요, 모델 80번, 저장하지 않음) | `evals/ch00_settings.py` | `uv run python evals/ch00_settings.py --live` | `_output/04-settings.txt` |
| 참고 | 기본 모델 고르기(키 필요) | `evals/ch00_model_probe.py` | 모델 이름을 인자로 줍니다 | `_output/05-model-probe.txt` |

`recorder.py` 끝의 `ask_llm`은 1장부터 쓰는 묻기 명령용입니다. `--live`로 물은 답은 저장하지 않습니다.

### `_steps/2-key-without-trial` 돌려 보기

같은 실패는 6단계가 키 없이 보여 주므로 읽기만 해도 됩니다. 직접 돌리려면 다음 순서를 지킵니다.
1. `src/agentkit/recorder.py`와 `recordings/ch00-replay.jsonl`을 다른 곳에 복사해 둡니다.
2. `_steps`의 `recorder.py`를 `src/agentkit/`에 덮어쓰고 `uv run python evals/ch00_replay.py --live`를 실행합니다(키 필요). 시도 번호가 없으니 모델은 요청마다 한 번씩만 부릅니다. 저장 이름의 모양이 달라 `--live` 없이는 `MissingRecording`이 납니다. 두 요청 모두 출력이 1가지로 나옵니다.
3. 복사해 둔 두 파일을 되돌립니다. 되돌리지 않으면 다시 보기와 테스트 2개가 실패합니다.

## 직접 고쳐 보기 (키 없이)

1. **세 번만 재 보기.** `evals/ch00_replay.py`의 `TRIALS = 10`을 `3`으로 바꾸고 `uv run python evals/ch00_replay.py`를 실행합니다. 안내문은 3가지, 도구 요청은 2가지입니다. 저장한 응답 가운데 앞의 세 번만 읽습니다. `10`으로 되돌립니다.
2. **요청을 바꾸고 다시 보기.** 같은 파일 `ASK`의 "큰 거"를 "작은 거"로 바꾸고 같은 명령을 실행합니다. `MissingRecording: 도구 요청#1/01-…: 요청이 저장할 때와 다름`으로 멈춥니다. 바뀐 질문에 옛 답을 보여 주지 않으려는 것입니다. "큰 거"로 되돌리면 다시 됩니다.

## 자주 만나는 오류

| 오류 | 원인 | 해결 |
|---|---|---|
| `ValueError: No API key was provided` | 키 없이 `--live` | `.env`에 키를 적거나 `--live`를 뺍니다 |
| `ValueError: …: PRICES에 가격을 먼저 적기` | `AGENT_MODEL`에 가격표에 없는 모델을 적음 | `llm.py`의 `PRICES`에 공식 가격을 적습니다 |
| `MissingRecording: … 요청이 저장할 때와 다름` | 지시문·도구·모델을 바꾸고 다시 보기 | `--live`로 새로 부릅니다 |
| `ValueError: 실행 이름과 시도 번호가 겹침` | 새로 부를 때 같은 이름과 시도 번호를 두 번 씀 | `recorder.run(이름, 시도)`를 실행마다 다르게 줍니다 |
