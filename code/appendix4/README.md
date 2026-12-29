# 부록 4 코드: 수만 행의 기록에서 찾게 하기

물푸레살림 운영 담당자가 "어젯밤 결제 오류가 언제부터, 어느 매장에서 늘었나"를 묻습니다. 기록은 52,428행이고 모두 씨앗값을 고정해 지어낸 것입니다. 도구가 결과를 돌려주는 방식을 바꿔 같은 과제로 잽니다. 완성본에는 세는 도구도 하나 더 있습니다. 이 폴더만으로 실행됩니다.

따라 하기: [부록 4 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/appendix4.html)

## 실행 (키 없이)

```console
uv sync
uv run pytest -q
uv run python _steps/1-four-shapes/show_shapes.py
uv run python -m mulpure.tasks.logs "어젯밤 결제 오류가 언제부터, 어느 매장에서 늘었나요? 모두 몇 건인가요?"
uv run python evals/appendix4_logs.py
uv run python evals/appendix4_show.py "말없이 자르기" t08 1
```
모두 저장한 응답을 다시 봅니다. 합쳐 몇 초 걸립니다.

새로 부르기(응답을 덮어씀. 끊기면 같은 명령으로 이어 갑니다). `OPENAI_API_KEY`가 필요하고 $1.41이 들었습니다. $4에 닿으면 스스로 멈춥니다.
```console
uv run python evals/appendix4_logs.py --live
AGENT_MODEL=gpt-6-luna uv run python -m mulpure.tasks.logs "질문" --live
```
환경 변수 이름: `OPENAI_API_KEY`, `GEMINI_API_KEY`(Gemini로 견줄 때), `AGENT_MODEL`(직접 물을 때 쓸 모델)

책의 기본 모델 Gemini로 잰 결과 다시 보기(키 없이). 응답 파일은 모델마다 따로 있습니다. 아래 명령들에서 `--model`을 빼면 gpt-6-luna의 저장분을 봅니다.
```console
uv run python evals/appendix4_logs.py --model gemini-3.5-flash-lite
uv run python evals/appendix4_show.py "말없이 자르기" t08 4 --model gemini-3.5-flash-lite
```
출력은 `_output/12-gemini-main.txt`(본 과제), `11-gemini-dev.txt`(개발용, `--dev --trials 1`), `13-gemini-runs.txt`(실행 넷)에 있습니다.

Gemini로 새로 부르기. `GEMINI_API_KEY`가 필요하고 2026-12-29에 개발용 과제가 $0.17, 본 과제가 $2.91 들었습니다.
```console
uv run python evals/appendix4_logs.py --live --dev --trials 1 --model gemini-3.5-flash-lite
uv run python evals/appendix4_logs.py --live --model gemini-3.5-flash-lite --cap 6
```

## 파일

- 그대로 가져옴: `agentkit`의 `loop.py`, `tools.py`, `state.py`, `fake.py`, `evals.py`(부록 2), `llm.py`, `recorder.py`(11장)
- 더함: `src/mulpure/event_log.py`(기록 만들기), `tasks/logs.py`(도구와 지시문), `log_answers.py`(채점), `evals/appendix4_logs.py`(견주기), `appendix4_local.py`와 `appendix4_server.py`(공개 모델로 재기, 서버 살피기), `appendix4_show.py`(실행 하나 읽기), `appendix4_big.py`(그대로 보내 보기), `evals/logs-dev.jsonl`(개발용 과제 8개), `logs-main.jsonl`(본 과제 30개)
- 새 의존성 없음

## 단계표

| 단계 | 무엇을 왜 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 그대로 보내면 어떻게 되는지 보기 | `evals/appendix4_big.py` | `uv run python evals/appendix4_big.py --live`(키 필요, $0.03. `--live`가 없으면 글자 수만) | `_output/00-too-big.txt` |
| 2 | 자르고, 자른 것을 말하게 하기 | `tasks/logs.py` 207~223행(`cut`), 98~108행(한 행만 더 읽기), `_steps/1-four-shapes/show_shapes.py` | 그 파일을 실행 | `_output/02-four-shapes.txt` |
| 3 | 세는 일은 코드가 하게 하기 | `tasks/logs.py` 120~136행(`count_events`의 몸통) | 위의 묻기 명령 | `_output/03-ask.txt` |
| 4 | 허용한 말만 SQL이 되게 하기 | `tasks/logs.py` 64~68행(`GROUPS`), 73~88행(`matching`) | `uv run pytest -q tests/test_logs.py` | 통과 |
| 5 | 판정 기준을 적고 재기 | `evals/appendix4_logs.py` 3~11행(기준) | `uv run python evals/appendix4_logs.py` | `_output/05-main.txt` |
| 6 | 틀린 실행과 맞은 실행 읽기 | `evals/appendix4_show.py` | 위의 `t08` 명령, 그다음 `uv run python evals/appendix4_show.py "집계와 안내까지" t08 1` | `_output/04-one-run.txt` |
| 7 | 조회에 상한 걸기 | `tasks/logs.py` 158~189행(`real_time`, `limited`, `count_rows`), `event_log.py`의 `open_log` | `uv run pytest -q tests/test_logs.py` | 통과 |
| 8 | 직접 써 보기 | `src/mulpure/my_jumps.py`(새로) | `uv run python _steps/2-my-jumps/try_my_jumps.py` | `_output/06-my-jumps.txt` |

### 우리 회사 모델로 재기

Ollama라면 문맥 길이를 이 측정과 같게 늘려 띄웁니다. 기본값은 GPU 메모리가 24GB보다 작으면 4,096이고, 이 과제는 한 번에 6,288토큰까지 썼습니다.
```console
OLLAMA_CONTEXT_LENGTH=32768 OLLAMA_NO_CLOUD=1 ollama serve
```
Windows PowerShell에서는 `$env:OLLAMA_CONTEXT_LENGTH=32768; $env:OLLAMA_NO_CLOUD=1; ollama serve`(해 보지 않음). 이미 떠 있는 Ollama는 먼저 끕니다.

그다음 다른 창에서 잽니다.
```console
uv run python evals/appendix4_local.py --live --model 모델이름 --url https://사내주소/v1
```
- `--url`을 빼면 내 컴퓨터의 Ollama(`http://127.0.0.1:11434/v1`)를 부릅니다.
- 먼저 `--dev --trials 1`을 붙여 개발용 과제 8개로 시간을 잽니다. 본 과제는 모두 180번 실행이고, 여기서는 모델을 부른 시간만 2시간 34분이었습니다.
- **이어 하기**: 끊기거나 멈추면 같은 명령을 다시 칩니다. 받은 응답은 `recordings/`의 `.part`에 있어 다시 부르지 않습니다. 서버 주소, 도구 정의, 답 길이 제한이 달라졌으면 두 조건이 섞이지 않게 멈춥니다. 서버의 문맥 길이나 모델 파일을 같은 이름으로 바꾼 것은 알아채지 못하므로 그때는 `.part`를 지우고 처음부터 잽니다.
- **다시 보기**: `--live`와 `--url`만 뺍니다. `--dev`, `--trials`, `--name`은 잴 때와 같게 둡니다.
- **이미 끝난 결과는 덮어쓰지 않습니다.** 책과 같은 `gemma4:e4b`로 재려면 `--name our`를 붙입니다. 응답이 다른 파일에 남습니다.
- 키를 받는 서버면 `code/.env`나 환경 변수에 `LOCAL_API_KEY`를 적습니다. 생각을 켜려면 `--think`, 네 구성을 모두 재려면 `--all`.
- 서버는 OpenAI의 Responses 방식(`/v1/responses`)을 받아야 합니다. `/v1/chat/completions`만 받는 서버로는 잴 수 없습니다. Ollama와 가짜 서버로만 확인했습니다.
- 주소가 회사 안인지는 코드가 확인하지 않습니다. 사람이 봅니다. 다른 컴퓨터와는 https를 씁니다. http로 키를 보내면 경고만 하고 그대로 보냅니다.

멈췄을 때 화면에 나오는 까닭(가짜 서버로 모두 재현함. 이름이 openai로 시작하는 오류도 `--url`의 서버에서 온 것입니다):

| 화면의 첫 줄 | 할 일 |
|---|---|
| `모델 서버에 연결하지 못함` | 서버가 켜져 있는지, 주소가 맞는지 봅니다 |
| `모델 서버가 첫 호출부터 오류를 내서 멈춤`, `잇달아 3번` | 서버의 기록을 보고 고친 뒤 같은 명령. 이 실패는 저장하지 않습니다. 서버가 멀쩡한데 같은 과제에서 되풀이되면 모델이 낸 도구 요청을 서버가 읽지 못하는 것일 수 있습니다 |
| `그런 모델이나 주소가 없음(404)` | 모델 이름, 주소 끝의 `/v1`, Responses 방식을 봅니다 |
| `키를 받지 않음(401)` | `LOCAL_API_KEY`를 고칩니다 |
| `문맥 길이를 넘음(400)` | 문맥 길이를 늘려 서버를 다시 띄웁니다. 그대로 이어 가면 같은 곳에서 또 멈춥니다 |
| `재던 조건이 바뀌어 이어 가지 않음` | 조건을 되돌리거나, `--name`을 붙이거나, `.part`를 지웁니다 |
| `이미 끝난 결과가 있어 멈춤` | 다시 보거나 `--name`을 붙입니다 |

## 직접 써 보기: 갑자기 늘어난 때 찾기 (키 없이)

1. `src/mulpure/my_jumps.py`를 새로 만듭니다. 10분마다의 건수를 받아, 기준 이상으로 처음 올라선 시각을 돌려줍니다.
```python
"""직접 써 보기: 갑자기 늘어난 때 찾기."""

def my_jumps(counts: dict[str, int], least: int = 5) -> list[str]:
    """10분 묶음에서 least건 이상으로 처음 올라선 시각들."""
    found, high = [], False
    for at, count in counts.items():
        if count >= least and not high:
            found.append(at)
        high = count >= least
    return found
```
2. `uv run python _steps/2-my-jumps/try_my_jumps.py`를 실행합니다.
```text
12월 13일 사랑점 결제 오류: 2026-12-13 21:40
12월 11일 마루점 결제 오류: 2026-12-11 17:50
12월 10일 하늘점 결제 오류: 2026-12-10 12:20
12월 9일 마루점 결제 오류: 늘어난 때 없음
```
3. 더 해 보기: `least`를 1로 낮추면 사고가 없던 12월 9일에도 두 시각이 나옵니다. 기준은 평소 건수를 보고 정합니다. 다 되면 `count_events`처럼 도구로 붙여 볼 수 있습니다. 이 도구를 붙인 구성은 재지 않았습니다.

되돌리기: 새로 만든 파일을 지웁니다. 완성본은 `_steps/2-my-jumps/src/`에 있습니다.

## 자주 겪는 오류

- `MissingRecording: … 요청이 저장할 때와 다름`: `MAX_ROWS`나 지시문, 도구 설명을 바꾸면 모델에 보내는 글이 달라져 저장한 응답을 쓸 수 없습니다. 되돌리거나 `--live`로 새로 부릅니다. 저장하지 않은 질문을 했을 때도 같습니다.
- `openai.OpenAIError: Missing credentials`: `--live`에 `OPENAI_API_KEY`가 없습니다. `code/.env`에 적습니다.
- `ValueError: No API key was provided`(Google 안내가 나옴): 직접 묻기에서 `AGENT_MODEL`을 적지 않으면 기본 모델인 Gemini를 부릅니다. `AGENT_MODEL=gpt-6-luna`를 붙입니다.

## 한계

- 모델 셋(gemini-3.5-flash-lite, gpt-6-luna, gemma4:e4b), 지어낸 기록 하나입니다. 사고는 늘 한 매장에 몰려 있고 평소 오류는 드물습니다. 실제 기록은 더 지저분합니다.
- 과제와 도구를 같은 사람(AI)이 만들었습니다. 세는 과제가 13개라 세는 도구에 유리합니다. 과제 종류의 비율이 다르면 합친 성공률도 달라집니다. 종류마다의 표를 함께 봅니다.
- '의심 접속'은 규칙이 분명한 질문입니다(5번 이상 잇달아 실패한 뒤 성공). 규칙을 말해 주지 않고 수상한 것을 찾게 한 것이 아닙니다. 헛짚음이 0인 것도 규칙이 분명해서일 수 있습니다.
- `find_login_streaks`는 준 기간 안의 기록만 봅니다. 기간이 시작되기 전의 실패는 세지 않습니다.
- **기록이 없는 기간도 0건으로 돌려줍니다.** 12월 5일을 물으면 `{"total": 0, "groups": []}`입니다. '없음'과 '볼 수 없음'이 같은 결과라 모델은 지시문의 한 줄에 기댑니다. gpt-6-luna는 세 구성에서 한 번씩, Gemini는 네 구성에서 5, 7, 3, 7번 틀렸습니다. 고치려면 가장 이른 기록의 시각을 함께 읽어, 물은 기간이 그보다 앞서면 `"note": "기록은 2026-12-07 00:00부터 있음. 그 앞은 확인할 수 없음"`을 더합니다. 돌려주는 글이 바뀌면 다시 재야 해서 여기서는 고치지 않았습니다. 없는 오류 코드를 물어도 0건으로 옵니다.
- 날짜 무늬에 `2026`이 박혀 있어 다른 해의 조회는 모두 거절됩니다. 실제로 쓸 때는 `^\d{4}-…`로 바꿉니다. 도구 설명이 바뀌므로 저장한 응답은 쓸 수 없게 됩니다.
- 상한 50행은 정한 값입니다. 다른 값은 재지 않았습니다.
