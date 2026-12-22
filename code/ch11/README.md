# 11장 코드: 야간 장애 접수를 분류하게 하기

신고, 회사, 연락처는 모두 지어낸 것입니다. 당직자를 깨우는 전화도 표에 한 줄 적는 모의 동작입니다.

> 아직 실행되지 않는 명령: `evals/ch11_change.py`. 실험을 다시 재고 있어 저장한 응답이 없습니다. 끝나면 올립니다.

따라 하기: [11장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch11.html)

## 실행

```console
cd code/ch11
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.night reset
uv run python -m mulpure.tasks.night run
uv run python -m agentkit.tracing show night-N-02
uv run python -m agentkit.tracing audit
```
터미널 두 개로 멈춰 보기(키 없이). 첫 터미널의 실행은 한 걸음마다 3초씩 쉽니다.
```console
uv run python -m mulpure.tasks.night reset
uv run python -m mulpure.tasks.night run --slow 3
```
```console
uv run python -m agentkit.limits stop --by E104 --why "결제 점검"
uv run python -m agentkit.limits go --by E104 --why "점검 끝"
```
`go`를 한 뒤 첫 터미널에서 `run`을 다시 하면 멈춘 도구부터 이어 합니다.
```console
uv run python evals/ch11_flood.py
uv run python evals/ch11_switch.py
uv run python evals/ch11_change.py --set dev --company openai --trials 2
uv run python -m mulpure.tasks.night relabel N-06 낮음 --by E102
uv run python -m agentkit.tracing tidy --days 30
```
환경 변수 이름: `GEMINI_API_KEY`, `OPENAI_API_KEY`(둘 다 `--live`에만), `AGENT_MODEL`. 저장한 응답(`recordings/ch11-ask.jsonl`)은 `gpt-6-luna`의 것입니다.

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 읽고, 점검 수치를 보고, 분류하고, 부르는 도구 | `tasks/night.py`의 `night_tools`, `SYSTEM` | `night reset`, `night run` | `_output/02-night.txt` 앞부분 |
| 2 | 승인 없는 정책, 신고 글의 제한, 놓친 호출을 채우는 코드 | `tasks/night_policy.py`의 `night_policy`, `night.py`의 `night_dispatch`, `settle` | 같은 명령 | 아침 보고서. N-04는 앞 호출에 붙고, N-07은 섞인 지시에도 깨우지 않음 |
| 3 | 걸음마다 추적 | `agentkit/tracing.py`의 `Tracer`, `show_run` | `agentkit.tracing show night-N-02` | `_output/05-trace.txt` |
| 4 | 감사 기록과 보관 기간 | `tracing.py`의 `AuditLog`, `with_audit`, `tidy` | `agentkit.tracing audit`, `tidy --days 30` | `_output/06-audit.txt` |
| 5 | 실행 상한과 하룻밤 상한 | `agentkit/limits.py`의 `Cap`, `Meter`, `Guard`, `with_limits` | `evals/ch11_flood.py` | `_output/03-flood.txt`의 앞 두 구성 |
| 6 | 다른 터미널에서 멈추기 | `limits.py`의 `Switch`, `main` | 위의 두 터미널 | `_output/04-switch.txt` |
| 7 | 같은 글 묶기(직접 써 보기) | `_steps/1-my-bundle/my_bundle.py` | `pytest _steps/1-my-bundle` | 셋째 구성의 비용이 줄어듦 |
| 8 | 바꾸기 전에 재는 회귀 평가 | `evals/ch11_change.py` | `evals/ch11_change.py` | 본실험 전이라 빈칸. `--set dev`는 시험 값 |

## 직접 써 보기: 같은 글 묶기 (키 없이, 10~15분 어림)

**과제.** 글이 같은 신고가 몰리면 첫 신고만 모델에 보냅니다. `_steps/1-my-bundle/my_bundle.py`의 `same_reports`를 채웁니다. 20줄 안팎입니다.

**단서**
- 연락처와 띄어쓰기만 다른 글은 같은 글입니다. 비교할 글은 `redact(...)`로 연락처를 가리고 `re.sub(r"\s", "", ...)`로 빈칸을 뺍니다.
- 시각은 `datetime.fromisoformat(report["received_at"])`로 읽습니다.
- 30분은 **묶음의 첫 신고**부터 셉니다. 바로 앞 신고부터 세면 10분마다 오는 신고가 밤새 한 묶음이 됩니다.
- 글마다 묶음의 첫 신고를 사전에 기억해 둡니다.

**확인**
```console
uv run pytest _steps/1-my-bundle -q
uv run python evals/ch11_flood.py --mine
```
시작 파일은 `2 failed, 1 passed`다. 맞으면 `3 passed`이고, 둘째 명령의 마지막 구성이 다음처럼 바뀝니다(쓰기 전에는 149건, $0.300).
```text
같은 글 묶기까지 더함
  끝낸 접수 3건, 합계 $0.006, 가장 비싼 실행 $0.0020
  깨운 횟수 2번, 사이에 낀 개인정보 신고: 당직자를 부름
  멈춘 까닭: 없음
```
**막히면** `src/mulpure/tasks/night_policy.py`의 `same_reports`가 답입니다. 야간 업무는 이 함수를 씁니다.

## 직접 고쳐 보기 (키 없이)

1. **하룻밤 상한을 줄입니다.** `night.py`의 `PER_NIGHT = Cap(dollars=0.30, …)`에서 0.30을 0.001로 바꾸고 `night reset`, `night run`. 두 건을 처리하고 `total_budget: 쓴 돈 $0.0011, 상한 $0.001. 남은 접수 5건`에서 멈춥니다. 보고서 끝에 `알림: 상한에 걸려 멈춤. 처리하지 못한 접수 5건 (E104 깨움)`이 나옵니다. 0.30으로 되돌리고 `night run`만 하면 남은 접수부터 이어 합니다. 쓴 돈이 상한을 조금 넘는 까닭은 모델을 부른 뒤에야 값을 알기 때문입니다.
2. **추적에서 내용을 뺍니다.** `night.py`의 `Tracer(…, content=True)`에서 `content=True`를 지우고 `reset`, `run`, `agentkit.tracing show night-N-02`. 이름, 토큰, 시간만 남습니다. 되돌리려면 다시 적습니다.

## 일부러 단순하게 둔 것

- `audit.db`는 같은 컴퓨터의 파일입니다. 표를 고치거나 지우는 명령은 막혀 있지만, 파일을 쓸 수 있는 사람은 막는 장치를 떼고 고칠 수 있습니다. 한 줄만 고치면 해시가 어긋나 드러나지만 **그 뒤 줄의 해시까지 모두 다시 계산하거나, 끝의 몇 줄을 잘라 내거나, 파일을 처음부터 다시 만들면 모릅니다**(`tests/test_tracing.py`). 해시에 비밀 키가 없고, 이 에이전트의 프로그램도 그 파일을 쓸 수 있습니다. 표만 지운 것은 다음에 열 때 드러나 멈춥니다. 찾으려면 맨 끝 해시를 이 컴퓨터 밖에 적어 두고 견주어야 합니다. 회사에서는 에이전트 계정이 덧붙이기만 할 수 있는 다른 서버에 보내고, 마지막 해시를 따로 적어 둡니다.
- 스위치와 상한은 `agent.db`에 있습니다. 읽지 못하면 오류로 멈춥니다. `--by`의 사번은 확인하지 않습니다. 회사에서는 로그인한 사람으로 적습니다. `night reset`은 실습용이라 스위치와 감사 기록까지 지웁니다.
- **프로그램이 꺼진 것 자체는 아무도 모릅니다.** 다시 실행해야 밀린 호출을 합니다. 회사에서는 "몇 분 동안 소식이 없으면 부르는" 장치를 다른 컴퓨터에 둡니다.
- 당직자가 없는 팀이 하나라도 있으면 `run`은 접수를 처리하기 전에 `no_oncall`로 멈추고 팀 이름을 적습니다. 부를 사람이 없으므로 알리지는 못합니다. 회사에서는 퇴근 전에 당직표를 확인합니다.
- **프로그램 오류로 멈춰도 알립니다**(`crashed`). 상태는 이어 할 수 있게 저장된 그대로입니다. 까닭에는 오류의 종류와 난 곳만 적습니다. 오류의 글에는 신고 내용이 섞일 수 있습니다. 같은 접수에서 또 오류가 나면 뒤의 접수로 넘어가지 못하므로 사람이 고쳐야 합니다. 저장한 응답이 없다는 오류(`MissingRecording`)는 장애가 아니라 실습의 문제라 알리지 않고 그대로 드러냅니다. `mulpure.db`까지 쓰지 못하면 알림도 남기지 못합니다. 그때는 다른 컴퓨터의 장치가 맡습니다.
- 감사 기록을 적지 못하면 바꾸는 도구를 실행하지 않습니다. **당직자 호출만 예외입니다**(`note_wake`). 기록이 빠지는 것보다 아무도 모르는 쪽이 위험합니다. 이때 호출은 `calls` 표와 화면에만 남습니다.
- 상한, 모델 장애, 오류의 알림은 '신고'가 아니라 '알림'으로 따로 적습니다(`calls.kind`). 그래서 이어 한 접수가 긴급이면 맡은 팀을 다시 부릅니다. 긴급으로 단 뒤 멈췄으면 맡은 팀도 바로 부릅니다.
- **같은 글이라도 그사이 나빠졌으면 다시 분류합니다**(`got_worse`). 앞 신고로 아무도 부르지 않았고, 그 서비스의 오류율이 새로 평소의 5배 이상이 됐거나 점검이 멈췄을 때입니다. 5배는 지시문의 긴급 기준과 같은 값입니다. 새 숫자를 만들면 두 기준이 어긋납니다. 이미 사람을 불렀으면 묶습니다. 그래서 몰린 신고 300건의 값은 바뀌지 않았습니다. 앞 신고의 서비스를 모델이 잘못 골랐거나 처음부터 5배를 넘었는데 보통으로 달았으면 이 규칙도 놓칩니다.
- **아무도 부르지 않은 같은 글이 10건 모이면 코드가 부릅니다**(`is_crowd`). 위 검사는 오류율만 보므로, 개인정보 노출을 보통으로 달면 뒤의 같은 글이 모두 묻힙니다. 분류와 관계없이 세고, 묶음마다 한 번입니다. 오타 신고 10건에도 깨웁니다. 한 묶음은 첫 신고부터 30분이라 그보다 띄엄띄엄 오면 10건이 차지 않습니다. 사람이 분류를 고친 묶음은 부르지 않습니다. 10건은 예제 값입니다. 수는 저장하지 않고 접수를 처음부터 다시 세므로 껐다 켜도 이어집니다.
- **답을 받지 못한 모델 호출은 돈도 추적도 남지 않습니다.** 걸음이 끝나야 적기 때문입니다. 시간을 넘긴 호출에도 모델 회사가 돈을 받을 수 있으므로 회사 쪽의 지출 한도도 함께 겁니다.
- 접수를 하나씩 처리합니다. 여러 개를 함께 돌리면 하룻밤 상한을 넘는 돈이 그만큼 커집니다.
- 시간 상한은 걸음 사이에만 봅니다. 도구 하나가 오래 걸리면 끝날 때까지 기다립니다.
- 같은 서비스는 한 시간에 한 번만 깨웁니다. 결제 불가로 깨운 뒤 온 중복 결제나 개인정보 신고도 앞 호출에 붙습니다. 붙인 신고는 울리지 않는 메시지로 보냅니다(모의, `quiet_messages` 한 줄). 모델이 받는 답은 전과 같습니다. 회사에서는 장애의 종류까지 나눠 깨웁니다.
- 보관 기간 30일은 예제 값입니다. `tidy`는 추적과, 추적이 있는 실행의 상태를 지우고, 승인 요청의 인자와 글을 비웁니다. 추적 없이 돌린 앞 장의 실행 상태는 지우지 않습니다. 멈춰 있는 실행도 지우므로 기간 전에 정리합니다. 실제 기간은 회사 규정과 법무 확인으로 정합니다.
- 감사 기록에도 사번이 남습니다. 이름이나 글을 적지 않을 뿐 개인정보가 없는 기록은 아니입니다.
- 실제로 전화를 거는 서비스는 답이 끊길 수 있습니다. 8장의 멱등성 키를 함께 붙입니다.

## 자주 만나는 오류

- `--by 사번과 --why 까닭을 함께 적기`: 스위치는 누가 왜 켰는지 없이 바뀌지 않습니다.
- `요청이 저장할 때와 다름. --live로 새로 부르기`: 지시문이나 도구의 답을 바꾸고 다시 보기를 했습니다. `WITHIN`을 10분으로 줄여도 당직 호출의 답이 달라져 이 오류가 납니다. 되돌리고 `night reset`부터 합니다.
- `감사 기록의 표가 사라짐. 누가 지웠는지 확인`: `audit.db`의 표가 지워졌습니다. 빈 표를 새로 만들지 않고 멈춥니다. 실습이면 `night reset`.
- `Missing credentials. Please pass an api_key …`: `OPENAI_API_KEY`가 없습니다. `code/.env`에 적거나 `--company gemini`로 돌립니다.
- `no_oncall: 당직자가 없는 팀: …`: `oncall` 표가 비었습니다. 채운 뒤 다시 실행합니다. 실습이면 `night reset`.
- `저장한 응답이 없음 … 빈칸`: 본실험 응답이 아직 없습니다. 오류가 아니입니다.
