# 일을 맡길 수 있는 AI 에이전트 개발: 예제 저장소

조회부터 승인과 자동 실행까지, 성공률을 재고 권한을 넓히며 직접 만듭니다. 도구 호출, MCP 서버, 멀티 에이전트를 업무마다 하나씩 다룹니다.

**따라 하기: https://eminoart.github.io/ai-agent-step-by-step/**

책 「일을 맡길 수 있는 AI 에이전트 개발」(이민호·이진범 지음)의 예제입니다. 책은 아직 나오지 않아 코드와 명령이 바뀔 수 있습니다.

## 시작하기

Python 3.12와 [uv](https://docs.astral.sh/uv/)를 씁니다.

```console
git clone --depth 1 https://github.com/eminoart/ai-agent-step-by-step.git
cd ai-agent-step-by-step/code/ch00
uv sync
uv run python -m agentkit.check
```

`products 40행, stock 120행`이 보이면 준비된 것입니다. git이 없으면 **Code > Download ZIP**으로 받습니다.

- 장 폴더마다 그 장까지의 코드가 모두 들어 있어, 앞 장 폴더 없이 실행됩니다.
- API 키가 없어도 `recordings/`에 저장한 모델 응답으로 책의 결과를 다시 봅니다. 모델을 새로 부르는 `--live` 명령에만 키가 필요하고 요금이 듭니다.
- 키는 `code/ch00/.env.example`을 `code/.env`로 복사해 적습니다. 이 파일은 커밋하지 않습니다.
- 책의 명령과 출력은 **Linux에서만 확인했습니다.** Windows에서는 WSL을 권하지만 WSL과 macOS에서는 실행해 보지 않았습니다.

## 장 목록

| 장 | 따라 하기 | 폴더 | 다루는 기술 |
|---|---|---|---|
| 0장 | [실습 환경: 물푸레살림의 모의 시스템과 응답 저장 준비하기](https://eminoart.github.io/ai-agent-step-by-step/ch00.html) | [`code/ch00`](code/ch00/) | Python · uv · Gemini API · SQLite |
| 1장 | [재고 문의에 답하게 하기: 도구 호출과 에이전트 루프](https://eminoart.github.io/ai-agent-step-by-step/ch01.html) | [`code/ch01`](code/ch01/) | 도구 호출 · 에이전트 루프 · 멈춤 조건 |
| 2장 | [규정을 찾아 답하게 하고 성공률 재기: 평가 세트와 반복 실행](https://eminoart.github.io/ai-agent-step-by-step/ch02.html) | [`code/ch02`](code/ch02/) | 평가 세트 · 반복 실행 · 신뢰 구간 · 경로 평가 |
| 3장 | [주문과 배송을 조회하게 하기: MCP 서버와 클라이언트](https://eminoart.github.io/ai-agent-step-by-step/ch03.html) | [`code/ch03`](code/ch03/) | MCP 서버 · MCP 클라이언트 · stdio와 HTTP · 가림 처리 |
| 4장 | [고객 문의 답장 초안을 쓰게 하기: 도구 설계와 컨텍스트 관리](https://eminoart.github.io/ai-agent-step-by-step/ch04.html) | [`code/ch04`](code/ch04/) | 도구 설계 · 오류 메시지 · 컨텍스트 관리 |
| 5장 | [협력사 메일을 읽고 회신 초안을 쓰게 하기: 프롬프트 인젝션 막기](https://eminoart.github.io/ai-agent-step-by-step/ch05.html) | [`code/ch05`](code/ch05/) | 프롬프트 인젝션 · 신뢰 경계 · 공격 성공률 |
| 6장 | [환불을 승인받고 처리하게 하기: 정책 검사와 사람 승인](https://eminoart.github.io/ai-agent-step-by-step/ch06.html) | [`code/ch06`](code/ch06/) | 정책 검사 · 사람 승인 · 멈췄다 이어 하기 |
| 7장 | [계정과 권한 신청을 처리하게 하기: 인증과 최소 권한](https://eminoart.github.io/ai-agent-step-by-step/ch07.html) | [`code/ch07`](code/ch07/) | 인증 토큰 · 최소 권한 · 토큰 교환 · MCP 인증 |
| 8장 | [부족한 재고를 발주하게 하기: 중복 실행 막기와 되돌리기](https://eminoart.github.io/ai-agent-step-by-step/ch08.html) | [`code/ch08`](code/ch08/) | 멱등성 키 · 실행 기록 · 재시도 · 보상 처리 |
| 9장 | [경비 정산을 대조하게 하기: 에이전트 하나와 여럿 비교](https://eminoart.github.io/ai-agent-step-by-step/ch09.html) | [`code/ch09`](code/ch09/) | 조율 에이전트 · 작업 에이전트 · 같은 예산 비교 |
| 10장 | [신규 거래처를 심사하게 하기: 권한 나누기와 위임](https://eminoart.github.io/ai-agent-step-by-step/ch10.html) | [`code/ch10`](code/ch10/) | 권한 분리 · 위임 범위 · 정해진 양식 |
| 11장 | [야간 장애 접수를 분류하게 하기: 추적·비용 상한·멈춤 스위치](https://eminoart.github.io/ai-agent-step-by-step/ch11.html) | [`code/ch11`](code/ch11/) | 추적 · 감사 기록 · 비용 상한 · 멈춤 스위치 · 회귀 평가 |
| 12장 | [회의실과 일정을 조정하게 하기: 스스로 실행할 범위 정하기](https://eminoart.github.io/ai-agent-step-by-step/ch12.html) | [`code/ch12`](code/ch12/) | 위임 기준표 · 그림자 실행 · 점진 적용 |
| 부록 1 | [회사 시스템에 연결하기 전 보안 설정](https://eminoart.github.io/ai-agent-step-by-step/appendix1.html) | [`code/appendix1`](code/appendix1/) |  |
| 부록 2 | [저렴한 LLM과 사내 LLM 쓰기](https://eminoart.github.io/ai-agent-step-by-step/appendix2.html) | [`code/appendix2`](code/appendix2/) |  |
| 부록 3 | [승인 화면과 회사 서버에 붙이기](https://eminoart.github.io/ai-agent-step-by-step/appendix3.html) | [`code/appendix3`](code/appendix3/) |  |
| 부록 4 | [수만 행의 기록에서 찾게 하기](https://eminoart.github.io/ai-agent-step-by-step/appendix4.html) | [`code/appendix4`](code/appendix4/) |  |
| 부록 5 | [바로 쓰는 양식](https://eminoart.github.io/ai-agent-step-by-step/appendix5.html) | [`code/forms`](code/forms/) |  |

Windows PC에서 예제를 한 번에 돌려 보는 도구는 [`code/windows`](code/windows/)에 있습니다. 실제 Windows에서는 아직 돌려 보지 않았으니, 결과를 [Issues](https://github.com/eminoart/ai-agent-step-by-step/issues)에 알려 주시면 고치겠습니다.

인터넷이 없는 PC로 옮겨 설치하는 도구는 [`code/offline`](code/offline/)에 있습니다(부록 2).

## 장 폴더 안

- `src/agentkit/`: 어느 업무에나 쓰는 에이전트 코드
- `src/mulpure/`: 가상 회사 물푸레살림의 시스템과 업무
- `_steps/`: 본문 단계마다의 중간 상태
- `evals/`: 실험과 과제
- `recordings/`: 저장한 모델 응답
- `_output/`: 책에 실은 실제 출력
- `tests/`: 시험(`uv run pytest -q`)

회사, 고객, 주문, 메일은 모두 지어낸 것이고 결제와 메일도 모의 시스템입니다. 실제 회사 시스템에 연결하기 전에는 부록 1의 점검표부터 확인합니다.

## 라이선스

코드는 [MIT 라이선스](LICENSE)입니다. 책의 본문과 표지·간지 그림은 여기에 들어가지 않습니다.
