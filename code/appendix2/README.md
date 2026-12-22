# 부록 2 코드: 저렴한 LLM과 사내 LLM 쓰기

2장의 규정 업무와 과제 30개를 그대로 쓰고 모델만 바꿉니다. 규정과 직원은 모두 지어낸 것입니다. 2장의 파일은 고치지 않았고, 이 폴더만으로 실행됩니다.

따라 하기: [부록 2 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/appendix2.html)

## 실행 (키와 공개 모델 없이)

```console
uv sync
uv run pytest -q
uv run python _steps/1-same-shape/same_shape.py
uv run python evals/appendix2_models.py
uv run python evals/appendix2_reread.py
uv run python -m mulpure.show_routes
```
모두 저장한 응답을 다시 봅니다. 합쳐 몇 초 걸립니다.

## 내 컴퓨터에서 공개 모델 띄우기

1. Ollama를 https://ollama.com/download 에서 내려받아 설치합니다. macOS, Windows, Linux용이 있습니다. 이 책은 Linux에서만 해 봤습니다.
2. 서버를 띄웁니다. 앱을 설치했으면 이미 떠 있을 수 있습니다. 그때는 앱을 끄고 아래처럼 띄우거나, 앱 설정에서 문맥 길이를 바꿉니다.
```console
OLLAMA_CONTEXT_LENGTH=16384 OLLAMA_NO_CLOUD=1 ollama serve
```
   Windows PowerShell에서는 `$env:OLLAMA_CONTEXT_LENGTH=16384; $env:OLLAMA_NO_CLOUD=1; ollama serve`(해 보지 않음).
3. 다른 터미널에서 모델을 받습니다. 6.6GB다. 더 작은 것은 `qwen3.5:4b`(3.3GB).
```console
ollama pull gemma4:e4b
```
4. 이름만 바꿔 묻습니다(`_output/06-ask-local.txt`). `.env`에 `AGENT_MODEL=gemma4:e4b`라고 적어도 됩니다.
```console
AGENT_MODEL=gemma4:e4b uv run python -m mulpure.tasks.rules E105 "아내가 출산했어요. 휴가 며칠 써요?" --live
```
- 메모리는 이 실험에서 모델 하나에 5~8GB를 썼습니다. 16GB 컴퓨터에서 두 모델이 함께 올라가자 하나가 꺼졌습니다. 하나만 띄우려면 `OLLAMA_MAX_LOADED_MODELS=1`을 함께 적습니다.
- 서버는 기본값으로 `127.0.0.1:11434`에만 열리고 **인증이 없습니다.** `OLLAMA_HOST`로 다른 컴퓨터에 열면 누구나 부를 수 있습니다.

새로 부르기(응답을 덮어씀. 끊기면 같은 명령으로 이어 갑니다):
```console
uv run python evals/appendix2_models.py --live gemma4:e4b
```

환경 변수 이름: `OPENAI_API_KEY`(gpt-6-luna를 새로 부를 때), `GEMINI_API_KEY`, `AGENT_MODEL`

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 모델만 바꿔도 같은 모양인지 보기 | `src/agentkit/llm.py`의 `LocalLLM`, `_steps/1-same-shape/same_shape.py` | 그 파일을 실행 | `_output/01-same-shape.txt`: 세 모델의 도구 요청이 같은 모양 |
| 2 | (선택) 공개 모델을 띄워 직접 묻기 | 위 '내 컴퓨터에서' | 위와 같음 | `_output/06-ask-local.txt` |
| 3 | 같은 과제로 재기 | `evals/appendix2_models.py` | 그 파일을 실행 | `_output/02-models.txt` |
| 4 | 실패한 답을 읽고 다시 세기 | `evals/appendix2_read.json`, `appendix2_reread.py` | 그 파일을 실행 | `_output/05-reread.txt` |
| 5 | 업무마다 모델 고르기 | `src/agentkit/routes.py`, `src/mulpure/model_routes.py` | `uv run python -m mulpure.show_routes` | `_output/03-routes.txt` |
| 6 | 직접 써 보기 | `src/mulpure/my_choose.py` | `uv run python _steps/2-my-choose/try_my_choose.py` | `_output/04-my-choose.txt` |

### 모델을 바꿀 때 실제로 달라진 것

- 같은 것: 도구 설명을 보내는 모양, 돌아온 `function_call`의 칸(`name`, `arguments`, `call_id`), 결과를 돌려주는 방법. OpenAI의 Responses 방식을 Ollama도 받습니다. `store`와 `prompt_cache_options`를 함께 보내도 오류가 없었습니다. 그래서 `LocalLLM`은 `OpenAILLM`의 `ask`를 그대로 씁니다.
- 주소와 이름 말고도 바꾼 것: 키(확인하지 않는 자리 채우기), 생각 끄기(`reasoning`의 `effort`를 `none`), 기다리는 시간(60초에서 20분), 서버의 문맥 길이, 가격표의 0.
- 달라지지 않는 것은 형식뿐입니다. 요청의 모양이 같다고 답의 질이 같은 것은 아니입니다.
- 생각을 켜면 응답의 `encrypted_content`라는 칸에 생각이 **암호 없이 그대로** 들어 있었습니다. 응답을 저장하면 그 글도 남습니다.
- Gemini는 모양이 다릅니다(`GeminiLLM`이 바꿔 줍니다).

## 직접 써 보기: 업무에 맞는 모델 고르기 (키 없이)

1. `src/mulpure/my_choose.py`를 새로 만듭니다. 업무의 조건, 재서 통과한 모델의 목록, 켜져 있는 모델을 받아 하나를 고릅니다.
```python
"""직접 써 보기: 업무에 맞는 모델 고르기."""

INSIDE = {"사내 모델"}

def my_choose(inside_only: bool, passed: list, alive: set) -> str:
    """통과했고, 보내도 되고, 켜져 있는 첫 모델. 없으면 '사람에게'."""
    for name in passed:
        if inside_only and name not in INSIDE:
            continue
        if name in alive:
            return name
    return "사람에게"
```
2. `uv run python _steps/2-my-choose/try_my_choose.py`를 실행합니다.
```text
공개 자료, 둘 다 켜짐: 사내 모델
공개 자료, 사내 모델 꺼짐: 싼 모델
고객 정보, 둘 다 켜짐: 사내 모델
고객 정보, 사내 모델 꺼짐: 사람에게
고객 정보, 싼 모델만 통과: 사람에게
공개 자료, 통과한 모델 없음: 사람에게
```
3. 더 해 보기: `inside_only`를 보는 두 줄을 지우고 다시 실행합니다. 넷째와 다섯째 줄이 `싼 모델`로 바뀝니다. 사내 모델이 꺼진 순간 고객 정보가 밖으로 나간다는 뜻입니다.

되돌리기: 새로 만든 파일을 지웁니다. 완성본은 `_steps/2-my-choose/src/`에 있습니다.

## 한계

- 작은 공개 모델 두 개, CPU 한 대, 지시문 하나, 과제 30개의 결과입니다. **더 큰 모델이나 GPU 서버에서 도는 사내 LLM이 어떨지는 말할 수 없습니다.** 시간도 GPU 서버와 다릅니다.
- 지시문은 2장에서 Gemini로 다듬은 것을 그대로 썼습니다. 모델마다 맞춰 고치면 성공률이 오를 수 있습니다. 여기서는 그 일을 하지 않았습니다.
- 공개 모델은 생각을 끄고 쟀습니다. 켰을 때의 성공률은 재지 않았습니다. 시험 질문 하나에서 `qwen3.5:4b`는 44초가 92초, `gemma4:e4b`는 17초가 130초가 됐습니다.
- 두 모델은 Q4_K_M으로 줄인 파일입니다. 줄이지 않은 모델과 답이 다를 수 있습니다.
- 컴퓨터 값, 전기, 관리하는 사람의 시간은 재지 않았습니다. "모델 사용료 0"이 공짜라는 뜻은 아니입니다.
- 실험 초반에 같은 컴퓨터에서 테스트를 몇 번 돌려 앞의 몇 개는 시간이 조금 길게 나왔을 수 있습니다.

### 사내 LLM으로도 사라지지 않는 위험

- 도구가 바꾸는 시스템은 그대로입니다. 틀린 환불, 틀린 권한 부여는 모델이 어디서 돌든 같습니다(6~8장의 검사와 승인).
- 공격 문장이 든 메일과 문서는 사내 모델도 읽습니다(5장).
- 실행 기록, 저장한 응답, 추적에는 개인정보가 그대로 남습니다. 볼 수 있는 사람과 보관 기간을 정합니다(3장, 11장).
- 새로 생기는 일: 모델 서버의 인증(Ollama에는 없음), 모델 파일의 출처와 라이선스 확인, 고장 대응, 성능이 바뀌지 않게 판을 고정하는 일.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `APIConnectionError: Connection error.` | 모델 서버가 꺼져 있음 | `ollama serve`를 다른 터미널에서 띄웁니다 |
| `404 - model '…' not found` | 받지 않은 모델 이름 | `ollama pull 이름` |
| `400 - request (… tokens) exceeds the available context size (4096 tokens)` | 문맥 길이의 기본값이 작음(GPU 메모리 24GB 미만이면 4,096) | `OLLAMA_CONTEXT_LENGTH`를 늘려 서버를 다시 띄웁니다. 메모리를 더 씁니다 |
| `NoModel: 쓸 수 있는 모델이 없음. 사람에게 넘기기` | 통과한 모델이 없거나 사내 모델이 꺼짐 | 일부러 멈춘 것입니다. 사내 모델을 다시 띄우거나 사람이 처리합니다 |

이 실험의 과제는 한 번에 보낸 입력이 가장 길 때 2,015토큰이라 4,096으로도 됐을 것입니다. 대화가 길어지는 업무에서는 넘칠 수 있습니다.
