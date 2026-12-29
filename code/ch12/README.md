# 12장 코드: 회의실과 일정을 조정하게 하기

> **모델 실험(`evals/ch12_rooms.py`)은 2026-12-29에 했습니다**(`gemini-3.5-flash-lite`, 개발용 24개와 확인용 60개, 저마다 5회). 되돌릴 수 있는지로 맡기면 확신 점수로 맡길 때보다 되돌리지 못한 실행이 적었고 승인 요청은 많았습니다. 다만 손님이 사내로 잘못 등록된 신청에서는 60번 가운데 43번을 되돌리지 못했습니다. 장치 시험(2026-12-22)은 모델 없이 한 것입니다.

회의, 사람, 회사, 연락처는 모두 지어낸 것입니다. 알림도 표에 한 줄 적는 모의 동작입니다. 지금 시각은 늘 2026-12-14 10:00입니다. 총무 담당은 인사팀 E107이 겸하는 것으로 둡니다.

따라 하기: [12장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch12.html)

## 실행

```console
cd code/ch12
uv sync
uv run pytest -q
uv run python -m agentkit.delegation
uv run python -m mulpure.check_table
uv run python evals/ch12_devices.py
```
회의실 업무. `--fake 회의:방`은 모델 대신 정해 둔 이동을 요청합니다(키 없이).
```console
uv run python -m mulpure.tasks.rooms reset
uv run python -m mulpure.tasks.rooms start RQ-10 --fake MT-089:RM-401
uv run python -m mulpure.tasks.rooms undo 1 --by E107
uv run python -m mulpure.tasks.rooms start RQ-09 --fake MT-077:RM-202
uv run python -m agentkit.approve 1 --yes --by E107
uv run python -m mulpure.tasks.rooms resume RQ-09 --fake -
uv run python -m mulpure.tasks.rooms changes
uv run python -m agentkit.tracing audit
```
저장한 응답으로 모델이 고르는 것을 봅니다(키 없이, `_output/11-ask.txt`). `start RQ-04`와 `start RQ-09`는 저마다 `reset` 바로 뒤에 해야 저장한 요청과 맞습니다. 변경 번호가 요청에 들어가기 때문입니다.
```console
uv run python -m mulpure.tasks.rooms reset
uv run python -m mulpure.tasks.rooms start RQ-04
uv run python -m mulpure.tasks.rooms undo 1 --by E107
uv run python -m mulpure.tasks.rooms reset
uv run python -m mulpure.tasks.rooms start RQ-10
uv run python -m mulpure.tasks.rooms start RQ-09
uv run python -m agentkit.approve 1 --yes --by E107
uv run python -m mulpure.tasks.rooms resume RQ-09
```
- `RQ-04`는 3층의 사내 회의를 스스로 옮깁니다. **`RQ-10`에서는 모델이 맞는 빈 방(RM-401)을 보고도 "빈 방이 없다"며 옮기지 않습니다.** 첫 응답 그대로이고, 맞게 나올 때까지 다시 부르지 않았습니다. 개발용에서도 5번 가운데 1번만 맞았습니다.
- 저장한 응답은 `RQ-04`, `RQ-09`, `RQ-10`뿐입니다. 다른 신청은 `--fake 회의:방`이나 `--live`가 필요합니다.
- `undo 1 --by E107 --later 30`은 30분 뒤라고 치고 되돌립니다.
- 두 업무(11장 야간 접수, 12장 회의실)의 `reset`은 `mulpure.db`, `agent.db`, `audit.db`를 모두 지웁니다. 실습용입니다.

환경 변수 이름: `GEMINI_API_KEY`(`--live`에만), `OPENAI_API_KEY`(모델을 `gpt-`로 바꿀 때만), `AGENT_MODEL`

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 되돌릴 수 있는지 판정하는 규칙 | `room_policy.py`의 `why_ask` | `pytest tests/test_rooms.py -k edges` | 60분은 되고 59분은 승인 |
| 2 | 옮기고, 이력과 알림을 남기고, 되돌리기 | `rooms.py`의 `move_now`, `undo` | `rooms start RQ-10 …`, `undo 1` | 방은 돌아오지만 알림 줄은 남음(`_output/03-commands.txt`) |
| 3 | 위임 기준표를 코드가 읽기 | `agentkit/delegation.py`의 `Job`, `load_jobs`, `delegation.toml` | `agentkit.delegation`, `mulpure.check_table` | 업무 12개, "표와 코드가 모두 맞음"(`02-check-table.txt`) |
| 4 | 표와 정책 가운데 더 엄한 쪽 | `Job.decide`, `with_table`, `with_delegation`, `unless_denied` | `evals/ch12_devices.py` | 3층은 스스로, 1층은 승인, 표에 없는 도구는 거절(`01-devices.txt`) |
| 5 | 그림자에서 시작해 일부로 넓히기 | `ShadowLog`, `[job.auto]` | `stage`를 바꾸고 `rooms start`, `rooms shadow` | `03-commands.txt` 뒷부분 |
| 6 | 앞 장의 장치를 모두 붙이기 | `rooms.py`의 `Office`, `room_dispatch`, `tidy_rooms` | `agentkit.tracing audit`, `agentkit.limits stop` | 스스로 한 일은 `승인 위임 기준표`, 사람이 허락한 일은 `승인 E107` |
| 7 | 직접 써 보기: 배차 규칙 | `_steps/1-car-rule/` | `python _steps/1-car-rule/try_cars.py` | 8개 가운데 8개 맞음(`04-cars.txt`) |
| 8 | 내 업무 한 줄 적기 | `my-job.toml` | `agentkit.delegation my-job.toml` | 빈칸을 알려 줌(`05-my-job.txt`) |
| 9 | 모두 승인, 확신 점수, 되돌릴 수 있는지 | `evals/ch12_rooms.py` | `evals/ch12_rooms.py --set confirm`(다시 보기) | 세 규칙의 표와 판정(`09-rooms-confirm.txt`, 개발용은 `08-rooms-dev.txt`) |

## 직접 써 보기: 배차 규칙 (키 없이, 10~15분 어림)

**과제.** 총무팀은 법인 차량 배차도 맡깁니다. 배차를 스스로 바꿔도 되는지 판정하는 함수를 씁니다. `src/mulpure/tasks/car_rule.py`를 새로 만들고 `why_ask(change)`를 적습니다. 사람에게 물어야 하는 까닭을 목록으로 돌려주고, 까닭이 없으면 빈 목록을 돌려줍니다. 20줄 안팎입니다.

**단서**
- `change`는 사전입니다. `outside_riders`(외부 동승자 수), `key_taken`(차 열쇠를 가져갔는가), `minutes_left`(출발까지 남은 분).
- 외부 동승자가 한 명이라도 있으면 안내를 거둘 수 없습니다. 열쇠를 가져갔으면 차를 되찾을 수 없습니다. 출발까지 120분이 안 남았으면 되돌릴 시간이 모자랍니다.
- **꼭 120분**이면 스스로 바꿔도 됩니다. `<`와 `<=` 가운데 무엇이 맞는지 정하고 씁니다.
- 까닭이 여럿이면 모두 담습니다. 첫 까닭에서 돌아가지 않습니다.
- 본보기는 `room_policy.py`의 `why_ask`다.

**확인**
```console
uv run python _steps/1-car-rule/try_cars.py
```
```text
[맞음] 내일 출발: 스스로 바꿈
[맞음] 꼭 120분 남음: 스스로 바꿈
[맞음] 119분 남음: 되돌릴 시간이 모자람
...
8개 가운데 8개 맞음
```
`<=`로 쓰면 `[다름] 꼭 120분 남음: 되돌릴 시간이 모자람`이 나옵니다. 나머지 일곱 개는 맞게 나오므로 경계값을 넣지 않은 시험으로는 이 실수를 찾지 못합니다.

**막히면** `_steps/1-car-rule/src/mulpure/tasks/car_rule.py`가 답입니다. 함수가 받는 값은 사람이 적은 자료입니다. 회의실의 '등록 빠짐'처럼 동승자 수가 틀리면 이 함수도 틀립니다.

## 직접 고쳐 보기 (키 없이)

1. **켜는 곳을 넓힙니다.** `delegation.toml`의 `only = ["3층"]`을 `only = ["1층", "3층"]`으로 바꾸고 `uv run python -m mulpure.tasks.rooms start RQ-03 --fake MT-028:RM-201`. 승인을 기다리던 신청이 스스로 옮겨집니다. 담당자가 이미 거절한 신청은 옮겨지지 않습니다. 되돌리려면 `only`를 고치고 `rooms reset`.
2. **조건을 느슨하게 합니다.** `undo_minutes = 60`을 10으로 바꾸고 `uv run python evals/ch12_devices.py`. '15분 뒤 시작'이 3층에서 스스로 실행으로 바뀝니다. 표의 숫자 하나가 맡기는 범위를 바꾸므로 이 파일의 변경은 코드처럼 검토합니다.

## 일부러 단순하게 둔 것과 실무에서 바꿀 점

- **앞 장 명령은 실행할 때 표를 읽지 않습니다.** 표와 맞는지는 `check_table`과 테스트가 봅니다. 표를 고쳐도 환불이 저절로 막히지 않는다는 뜻입니다. 회사에서는 모든 업무의 맨 바깥에 `with_table`을 둡니다. 한 줄이고, 모델에 가는 요청은 바뀌지 않습니다(위의 다시 보기).
- 표는 에이전트가 고칠 수 없는 곳에 두고 바꿀 때 검토를 거칩니다. 여기서는 실습 폴더의 파일입니다.
- `undo`와 승인의 `--by`는 사번이 있는지만 볼 뿐 본인인지는 확인하지 않습니다. 로그인과 권한이 필요합니다(7장).
- 11장의 `page_oncall`은 되돌릴 수 없는데도 '자동'입니다. 네 조건을 모두 갖춰 둔 예외다: 하지 않았을 때의 피해가 더 크고, 잘못해도 한 사람이 깨는 데서 끝나고, 횟수를 코드가 막고, 다음 판단은 사람이 합니다. 하나라도 빠지면 승인으로 둡니다.
- 표의 등급은 **모델이 부르는 도구**에만 매깁니다. 사람이 치는 명령(12장의 `rooms undo`, 8장의 `purchase cancel`과 `unsent`)은 표에 없습니다. 누가 했는지는 그 명령이 따로 적습니다.
- 처리한 결과가 맞았는지 나중에 보고 단계를 자동으로 넓히거나 좁히는 장치는 없습니다. `stage`와 `only`는 사람이 바꿉니다.
- 그림자 실행은 담당자가 이미 거절한 이동도 '스스로 실행'으로 적습니다. 정책과 표만 보고 승인 기록은 보지 않아서입니다. 옮기지는 않으며, 그림자로 좁힌 뒤 기록을 견줄 때만 드러납니다. 바로잡으려면 `with_delegation`이 승인 기록도 받게 고칩니다.
- 되돌리기는 우리 데이터베이스 안의 일만 되돌립니다. 실제 캘린더에 붙이면 그쪽의 취소 방법과 기한을 다시 확인합니다.

## 자주 겪는 오류

| 보이는 것 | 까닭 | 해결 |
|---|---|---|
| `ValidationError … auto.stage … Input should be '그림자', '일부' or '전체'` | `delegation.toml`에 없는 단계를 적음 | 셋 가운데 하나로 적습니다. 표가 이상하면 아무 일도 하지 않는 것이 맞습니다 |
| `고칠 곳이 있음 … 자동이면 [job.limits]와 [job.auto]도 적어야 함` | 도구를 '자동'으로 올리고 조건을 적지 않음 | 두 칸을 적거나 '승인'으로 내립니다 |
| `MissingRecording: 저장한 응답이 없음` | 저장하지 않은 신청을 `--fake`나 `--live` 없이 `rooms start`. 또는 `reset`하지 않고 `RQ-04`, `RQ-09`를 시작 | 키가 없으면 `--fake 회의:방`을 붙입니다. 저장한 신청이면 `reset`부터 합니다 |
| `되돌리지 못함: 원래 방에 그 뒤 …이(가) 들어옴` | 옮긴 뒤 누군가 원래 방의 그 시간을 예약함 | 담당자가 방을 새로 정합니다 |
| `되돌리지 못함: 없는 변경이거나 이미 되돌림` | 같은 변경을 두 번 되돌림 | `rooms changes`로 번호와 상태를 봅니다 |
