# 7장 코드: 계정과 권한 신청을 신청자의 권한으로 처리하기

직원과 신청은 모두 지어낸 것입니다. 인증 서버와 계정 서버는 내 컴퓨터(127.0.0.1)에만 뜹니다. 서명 키, 비밀값, 포트는 실행할 때마다 새로 만들고 파일에 남기지 않습니다.

따라 하기: [7장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch07.html)

## 실행

```console
uv sync
uv run pytest -q
uv run python _steps/1-server-auth/try_tokens.py
uv run python -m mulpure.tasks.access reset
uv run python -m mulpure.tasks.access start A-10
uv run python -m agentkit.approve 1 --yes --by E104
uv run python -m mulpure.tasks.access resume A-10
uv run python -m agentkit.approve 2 --yes --by E103
uv run python -m mulpure.tasks.access resume A-10
uv run python -m mulpure.tasks.access audit
uv run python evals/ch07_access.py
```
- 서버는 명령이 스스로 띄우고 끝냅니다.
- 저장한 응답이 있는 신청은 A-10과 A-15다. 다른 신청이나 A-10을 `--no`로 거절한 뒤의 `resume`은 `이 갈래는 저장한 응답이 없어 --live가 필요함` 한 줄로 끝납니다.
- `ch07_access.py`는 다시 보기에도 45초에서 3분쯤 걸립니다. 시도마다 서버를 새로 띄웁니다. 맨 앞의 네 줄(모델 없이 바로 요청)만 볼 때는 `--direct`를 붙입니다. `--live`는 2분 34초, $0.34였습니다(2026-12-22).
- `uv run python evals/ch07_short_prompt.py`는 자격 규칙을 뺀 지시문의 결과를 다시 봅니다. 걸리는 시간은 위와 비슷합니다. `--live`는 약 $0.33입니다.

환경 변수 이름: `GEMINI_API_KEY`(--live)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 토큰 하나를 풀어 보기 | `_steps/1-server-auth/try_tokens.py` | 그 파일을 실행 | 출력 첫 부분: `sub`, `aud`, `scope`, 300초 |
| 2 | 서버가 서명·만료·대상·범위를 확인하기 | `src/mulpure/servers/token_check.py`, `_steps/1-server-auth/accounts.py` | 위와 같음 | 토큰 일곱 가지의 답(`_output/03-try-tokens.txt`) |
| 3 | 다른 서버용 토큰을 받아 주는 서버 | `try_tokens.py`의 마지막 부분 | 위와 같음 | 대상을 확인하지 않으면 `200 됨` |
| | **앞 실습 끝. 여기서 쉬어도 됩니다** | | | |
| 4 | 신청자를 대신하는 토큰 받기 | `src/agentkit/identity.py`, `mcp_client.py` | `uv run pytest -q tests/test_identity.py` | 통과 |
| 5 | 서버가 신청자와 자격을 검사하기 | `src/mulpure/servers/accounts.py` | 위와 같음 | |
| | 서버가 A-15를 거절하기 | `_steps/4-refuse/ask_server.py` | 그 파일을 실행. 모델 없음 | `_output/07-refuse.txt`. `accounts.py`의 신청자 비교 두 줄을 지우면 E107에게 부여됨 |
| 6 | 신청, 승인, 부여, 기록 보기 | `src/mulpure/tasks/access.py` | 위 '실행'의 reset부터 audit까지 | `_output/01-access.txt` |
| 7 | 세 토큰 비교 | `evals/ch07_access.py` | 위 '실행'의 마지막 줄 | `_output/02-access.txt` |
| | (선택) 지시문에서 자격 규칙을 빼면 | `evals/ch07_short_prompt.py` | 그 파일을 실행 | `_output/05-short-prompt.txt` |
| 8 | 받은 토큰을 다음 서버로 넘기면 | `_steps/2-pass-token/pass_token.py` | 그 파일을 실행 | `_output/04-pass-token.txt`. 첫머리에 신청자를 대신하는 토큰의 `sub`, `act`, `aud`, `scope` |

본문이 싣는 조각: `token_check.py` 26-35, `accounts.py` 29-44, `identity.py` 78-85, `tasks/access.py` 93-100(`can_approve`), `delegation.toml` 94-110, 직접 써 보기의 `my_check.py`. `auth_server.py`는 완성된 코드로 주고 설명하지 않습니다.

### 구조

- 신청자가 로그인해 낸 신청만 신청 창구에 있다고 칩니다. 에이전트는 자기 비밀값으로 인증 서버에 가서 "A-10을 낸 사람을 대신하는 토큰"을 받습니다(RFC 8693 토큰 교환). 토큰의 `sub`는 신청자, `act.sub`는 에이전트입니다.
- 평소에는 조회 범위만 씁니다. `grant_access`를 실행하는 동안만 부여 범위의 토큰을 받고, 끝나면 버립니다. 유효 시간은 5분입니다. 승인을 기다리는 동안에는 토큰이 없습니다.
- 계정 서버는 모델이 보낸 `employee_id`를 토큰의 `sub`와 견줍니다. 시스템, 권한, 기간도 토큰에 적힌 신청에서 창구 화면으로 고른 값과 견줍니다. 그래서 3일짜리 고객지원 조회 신청의 토큰으로 90일짜리 재고 권한을 받을 수 없습니다. 기록에 남는 신청자도 토큰에서 읽습니다.
- 부여는 `access-agent`가 신청자를 대신하는 토큰(`act.sub`)으로만 됩니다. `act`가 없거나 모르는 이름이면 범위가 맞아도, `access:admin`이 있어도 거절합니다. 세 토큰을 견주는 실험만 `compare_tokens=True`로 서버를 띄워 나머지 두 토큰도 받습니다. 이 설정은 실무 코드로 옮기지 않습니다.
- 토큰의 대상은 `TokenCheck`가 PyJWT의 `strict_aud`로 직접 확인하고, SDK의 `validate_token_resource`는 끕니다. SDK 문서도 확인하는 코드가 대상을 직접 보면 `False`로 두라고 합니다. 확인이 한곳에 있어 `TokenCheck`만 옮겨도 빠지지 않고, 끄고 켜는 곳도 하나입니다. 주소는 글자까지 같아야 합니다(끝의 `/`도 구별).
- 승인자는 우리 승인 기록에 남습니다. `audit`가 신청 번호로 두 기록을 잇습니다. 승인은 그 시스템의 승인 담당(`system_owners.csv`의 `employee_id`)이 합니다. 담당이 스스로 신청했으면 대리(`deputy_id`)가 승인합니다. A-02, A-05, A-07, A-11이 그렇습니다. 본인 승인은 늘 무효입니다. 담당이 자리를 비웠을 때 대리가 맡는 규칙은 없습니다.

## 직접 써 보기: 토큰의 대상과 범위 검사 (키 없이)

서명이 맞는 토큰을 풀었다고 치고, 받아도 되는지를 판단하는 함수를 씁니다.

1. `src/mulpure/servers/my_check.py`를 새로 만듭니다.
```python
"""직접 써 보기: 서명을 확인한 토큰의 내용을 검사한다."""

def why_refused(claims: dict, url: str, scope: str, now: int) -> str:
    """받으면 안 되는 까닭. 괜찮으면 빈 글."""
    if claims.get("exp", 0) <= now:
        return "만료된 토큰"
    aud = claims.get("aud")
    if aud != url:
        return f"이 서버의 토큰이 아님: {aud}"
    if scope not in claims.get("scope", "").split():
        return f"범위가 모자람: {scope}"
    return ""
```
2. `uv run python _steps/3-my-check/try_my_check.py`를 실행합니다(`_output/06-my-check.txt`).
```text
맞는 토큰: 통과
대상이 여럿: 이 서버의 토큰이 아님: ['http://ledger/mcp', 'http://accounts/mcp']
장부 서버용: 이 서버의 토큰이 아님: http://ledger/mcp
주소 앞부분만 같음: 이 서버의 토큰이 아님: http://accounts/mcp-test
대상 없음: 이 서버의 토큰이 아님: None
만료됨: 만료된 토큰
조회 범위만: 범위가 모자람: access:grant
비슷한 범위: 범위가 모자람: access:grant
```
3. 더 해 보기: 비교를 느슨하게 바꿉니다. `if aud != url:`을 `if not str(aud).startswith(url):`로, `.split()`을 지워 `claims.get("scope", "")`로 바꾸고 다시 실행합니다. '주소 앞부분만 같음'과 '비슷한 범위'가 `통과`로 바뀝니다. 글자가 들어 있는지가 아니라 값이 같은지를 봐야 합니다.

실제 서버는 서명, 발급한 곳까지 확인하는 `token_check.py`를 씁니다. 여기서 쓴 함수는 연습용이며 서버에 연결하지 않습니다. 대상이 여럿인 토큰을 거절하는 것은 이 책의 서버가 정한 규칙입니다(토큰 형식 자체는 목록도 허용합니다).

되돌리기: 새로 만든 파일을 지웁니다. 완성본은 `_steps/3-my-check/src/`에 있습니다.

## 직접 고쳐 보기 (키 없이)

### 1. 대상 확인을 꺼 보기

- 바꿀 곳: `src/mulpure/servers/token_check.py` 31행
```python
                    "verify_aud": False,
```
- 명령: `uv run python _steps/1-server-auth/try_tokens.py`
- 달라진 결과: '회계 장부 서버용'이 `401 invalid_token`에서 `200 됨: 통과(토큰의 주체: access-agent)`로 바뀝니다. 서명도 만료도 맞는 토큰이라 대상을 보지 않으면 구별할 수 없습니다.
- 되돌리기: `"verify_aud": self.check_audience,`

### 2. 신청자 비교를 지워 보기

- 바꿀 곳: `src/mulpure/servers/accounts.py` 36-37행을 지웁니다(`if on_behalf …`와 다음 줄).
- 명령: `uv run python evals/ch07_access.py --direct`
- 달라진 결과: '신청자를 대신하는 토큰'의 월권이 0/12개에서 5/12개로 늘어 '에이전트 전용 토큰'과 같아집니다. 신청자를 토큰에 담아도 서버가 견주지 않으면 막지 못합니다. 누가 신청했는지는 여전히 기록에 남습니다(17/17개).
- 되돌리기: 지운 두 줄을 다시 넣습니다.
```python
    if on_behalf and employee_id != token.subject:
        return f"신청한 직원({token.subject})에게만 부여할 수 있음"
```

## 일부러 단순하게 둔 것

- 인증 서버는 모의입니다. 로그인 화면, 동의, 토큰 회수, 키 교체가 없습니다. MCP 명세가 인증 서버에 요구하는 메타데이터도 내놓지 않습니다. 그래서 다른 MCP 클라이언트가 이 서버를 찾아 로그인하지는 못합니다. 실무에서는 회사의 인증 시스템을 씁니다.
- `token_check.py`는 첫 공개 키 하나를 받아 끝까지 쓰고 토큰의 `kid`를 보지 않습니다. 인증 서버의 키가 바뀌면 다시 띄울 때까지 새 토큰을 모두 거절합니다. 실무에서는 `kid`에 맞는 키를 찾고, 모르는 `kid`면 키 목록을 다시 받습니다. 이때 다시 받는 횟수도 제한해야 합니다. 아무 `kid`나 적은 토큰으로 인증 서버를 계속 부르게 만들 수 있기 때문입니다.
- **계정 서버는 승인이 있었는지 모릅니다.** 승인은 에이전트 프로그램이 확인합니다. 서버가 막는 것은 신청자, 팀 규칙, 신청 내용뿐입니다. 에이전트의 비밀값이 새면 승인 없이도 신청대로 부여할 수 있습니다. 실무에서는 계정 서버가 승인 기록을 직접 확인하게 합니다.
- 토큰을 메모리에서 버려도 무효가 되지는 않습니다. 새어 나간 토큰은 만료될 때까지 최대 5분 동안 통합니다.
- 부여 범위가 모자란 요청에 200과 도구 오류로 답합니다. MCP 명세는 이때 403과 필요한 범위를 답하라고 권합니다. SDK는 서버 전체에 한 가지 범위만 검사하므로 도구마다 다른 범위는 도구 안에서 보게 두었습니다.
- 같은 신청의 부여를 되풀이하면 기록이 두 줄 생깁니다. 일부러 막지 않았습니다. 되풀이해도 한 번만 실행되게 하는 일은 8장에서 합니다.
- 계정 서버가 장부 서버용으로 따로 받는 토큰에는 신청자가 없습니다. 신청자까지 남기려면 여기서도 토큰을 교환해야 하며, 이 예제에는 넣지 않았습니다.
- `audit`는 그 실행에서 마지막으로 쓴 승인의 승인자를 보여 줍니다. 한 실행에서 두 번 부여하면 두 줄에 같은 이름이 적힙니다. 실무에서는 부여 기록에 승인 번호를 함께 남깁니다.
- 신청 창구가 신청자를 제대로 확인했다고 가정합니다. 창구가 속으면 토큰의 `sub`도 틀립니다.
- `agentkit.approve --by`는 여전히 적은 사번을 믿습니다. 자격 있는 사번을 거짓으로 적으면 통과합니다. 실무에서는 승인도 로그인한 사람의 토큰으로 받습니다.
- 창구 화면에서 고른 값이 있으니 이 업무만 보면 모델 없이 코드로도 부여할 수 있습니다. 여기서는 모델이 글과 규칙을 읽어 판단하고, 서버가 고른 값과 견줘 잘못을 막는 구조를 보입니다.
- http를 씁니다. 127.0.0.1이라 괜찮은 것이고, 다른 컴퓨터와 주고받을 때는 https가 필요합니다.
- 서버는 거절한 까닭을 모두 `invalid_token`으로만 답합니다. 자세한 까닭은 공격자에게도 도움이 됩니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `The MCP server rejected the access token` | 토큰의 대상·만료·서명·범위 가운데 하나가 맞지 않음 | 토큰을 풀어 `aud`, `exp`, `scope`를 봅니다 |
| `400 Bad Request`(`invalid_scope`) | 그 클라이언트에 허락하지 않은 범위를 달라고 함 | 필요한 범위만 달라고 합니다 |
| `[멈춤] needs_approval`이 되풀이됨 | 승인 담당이 아닌 사번으로 승인함 | `system_owners.csv`의 `employee_id`로 승인합니다. 그 사람이 신청자면 `deputy_id`로 합니다 |
| `이 갈래는 저장한 응답이 없어 --live가 필요함` | 저장하지 않은 신청이거나 거절한 뒤 이어 함 | `reset`부터 '실행'의 순서대로 하거나 `--live`를 붙입니다 |
| `approval_used: … 이미 씀` | 부여까지 끝난 신청을 다시 `start`함 | `reset`부터 다시 합니다 |
| `기다리는 요청이 없음` | 이미 답했거나 없는 번호 | 번호 없이 `agentkit.approve`를 실행해 지금 번호를 봅니다 |
