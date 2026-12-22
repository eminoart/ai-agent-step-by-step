# 3장 코드: 주문과 배송을 MCP 서버로 조회하기

고객, 주문, 배송은 모두 지어낸 것입니다. 전화번호는 실제로 쓰지 않는 000으로 시작합니다.

따라 하기: [3장 실습 페이지](https://eminoart.github.io/ai-agent-step-by-step/ch03.html)

## 실행

```console
uv sync
uv run pytest -q
uv run python -m mulpure.tasks.orders C102 "MO-26005 언제 와요? 연락은 000-0000-2002로 주세요."
uv run python evals/ch03_connect.py
uv run python evals/ch03_private.py
```
- 실행은 `code/ch03`에서 합니다. 키는 `code/.env` 하나에 적으면 모든 장이 읽습니다. 장 폴더에 `.env`가 따로 있으면 그것을 먼저 읽습니다.
- 배송 API와 MCP 서버는 명령이 스스로 띄우고 끝냅니다. 배송 API 키도 실행할 때마다 새로 만듭니다.
- 묻기 명령의 `--live`는 답을 보여 주기만 하고 저장하지 않습니다. `recordings/`를 바꾸는 것은 `evals/`의 두 실험뿐입니다.
- 실험의 `--live` 비용은 `ch03_connect.py` 약 $0.33, `ch03_private.py` 약 $0.33이었습니다(2026-12-22). `--live` 실험은 응답을 받는 대로 `recordings/이름.part`에 적습니다. 도중에 멈춰도 원래 응답 파일은 그대로입니다. 같은 명령을 다시 실행하면 받은 응답은 건너뛰고 이어 갑니다. 끝까지 가면 정식 파일로 바뀝니다. 처음부터 다시 부르려면 `.part` 파일을 지웁니다.
- 서버를 따로 띄우려면 `MULPURE_DB=mulpure.db uv run python -m mulpure.servers.orders --http 8802`. 데이터베이스는 `uv run python -m agentkit.check`가 만듭니다. 끌 때는 서버를 띄운 터미널에서 Ctrl+C를 누릅니다.

환경 변수 이름: `GEMINI_API_KEY`(--live), `MULPURE_DB`, `SHIPPING_API_KEY`, `SHIPPING_API_URL`, `SHIPPING_API_PORT`(서버를 따로 띄울 때)

## 단계표

| 단계 | 하는 일 | 파일 | 명령 | 독자가 보는 결과 |
|---|---|---|---|---|
| 1 | 두 팀의 도구가 다르게 답하는 장면 | `_steps/1-two-teams/two_teams.py` | 그 파일을 실행 | `_output/06-two-teams.txt`: 취소 / 배송중 |
| 2 | 주문 MCP 서버 | `src/mulpure/servers/orders.py`, `run.py` | Inspector(아래) | `_output/05-inspector.txt` |
| 3 | MCP 도구를 1장의 도구로 바꾸기 | `src/agentkit/mcp_client.py` | `uv run pytest -q tests/test_mcp.py` | 통과 |
| 4 | 표준 출력에 로그를 찍어 보기 | `_steps/2-stdout-log/` | `uv run python _steps/2-stdout-log/try_noisy.py` | `_output/04-stdout-log.txt` |
| 5 | 있는 REST API 감싸기 | `src/mulpure/shipping_api.py`, `servers/shipping.py` | 6단계와 함께 | |
| 6 | 두 서버를 붙여 답하기, 가림 처리 | `src/agentkit/redact.py`, `src/mulpure/tasks/orders.py` | `uv run python -m mulpure.tasks.orders C102 "…"` | `_output/01-ask.txt` |
| 7 | 연결 방식 비교 | `evals/ch03_setup.py`, `ch03_connect.py` | `uv run python evals/ch03_connect.py` | `_output/02-connect.txt` |
| 8 | 모델 회사로 나간 값 세기 | `evals/ch03_private.py` | `uv run python evals/ch03_private.py` | `_output/03-private.txt` |

다른 클라이언트는 공식 MCP Inspector 2.20.0의 명령줄 방식입니다(Node.js 필요, 선택 실습). stdio와 HTTP 모두 됐습니다.
```console
npx -y @modelcontextprotocol/inspector@2.20.0 --cli http://127.0.0.1:8802/mcp --transport http --method tools/list
```

## 직접 써 보기: 주문 서버에 읽기 도구 하나 더하기 (키 없이)

"행주 10장입 세 개면 모두 몇 장이에요?"에 답할 도구입니다. 곱셈은 모델 대신 SQL이 합니다.

1. `src/mulpure/servers/orders.py`의 `if __name__ == "__main__":` 위에 더합니다.
```python
@mcp.tool(annotations=READ_ONLY)
def count_pieces(customer_id: CustomerId, order_no: OrderNo) -> dict:
    """주문 하나의 상품을 묶음이 아니라 낱개로 센다."""
    items = query(
        """SELECT name, quantity * pack_size AS pieces
        FROM orders JOIN order_items USING (order_no)
        JOIN products USING (sku)
        WHERE order_no = ? AND customer_id = ?""",
        order_no, customer_id,
    )
    if not items:
        raise ToolError(f"{customer_id}의 주문 가운데 {order_no}이(가) 없음")
    return {"items": items}
```
2. 다음을 실행합니다. Node.js와 모델이 필요 없습니다(`_output/07-my-tool.txt`).
```console
uv run python _steps/3-my-tool/call_tool.py count_pieces customer_id=C102 order_no=MO-26005
```
```text
find_orders (read): 고객의 주문을 최근 것부터 보여 준다.
get_order (read): 주문 하나의 상태, 운송장 번호, 상품과 결제 금액을 본다.
count_pieces (write): 주문 하나의 상품을 묶음이 아니라 낱개로 센다.

결과: {"items":[{"name":"빨아 쓰는 행주","pieces":30}]}
```
3. 서버에는 읽기 전용이라고 적었는데 `(write)`로 나옵니다. 연결하는 쪽이 적지 않은 도구는 바꾸는 일로 보기 때문입니다. `src/mulpure/tasks/orders.py`의 `ORDER_EFFECTS`에 `"count_pieces": "read",`를 더하고 다시 실행하면 `(read)`가 됩니다(`_output/08-my-tool-read.txt`).
4. 남의 주문은 막히는지 `customer_id=C101`로 바꿔 봅니다. `오류: Error executing tool count_pieces: C101의 주문 가운데 MO-26005이(가) 없음`이 나옵니다. SQL의 `customer_id = ?` 조건이 한 일입니다.

Node.js가 있으면 Inspector로도 같은 결과가 나옵니다(2번을 먼저 실행해 `mulpure.db`를 만든 뒤).
```console
npx -y @modelcontextprotocol/inspector@2.20.0 --cli uv run python -m mulpure.servers.orders --method tools/call --tool-name count_pieces --tool-arg customer_id=C102 --tool-arg order_no=MO-26005
```

**끝나면 꼭 되돌립니다.** 서버에 도구를 더하면 모델에 보내는 도구 목록이 바뀝니다. 그대로 두면 묻기 명령과 연결 방식 실험(`ch03_connect.py`)의 다시 보기가 `MissingRecording: … 요청이 저장할 때와 다름`으로 멈추고, 테스트 하나(`test_effect_comes_from_our_side`)도 실패합니다. 1과 3에서 더한 줄을 지우면 모두 원래대로 됩니다. 시작하기 전에 두 파일을 복사해 두면 쉽습니다. 완성본은 `_steps/3-my-tool/src/`에 있습니다.

## 직접 고쳐 보기 (키 없이)

1. **이름이 같은 도구를 붙여 보기.** `src/mulpure/tasks/orders.py`의 `yield order_side + shipping_side`를 `yield order_side + order_side`로 바꾸고 묻기 명령(`uv run python -m mulpure.tasks.orders C102 "…"`, 위와 같은 문장)을 실행합니다. 모델을 부르기 전에 `ValueError: 도구 이름이 겹침: find_orders, get_order`로 멈춥니다. 이 검사가 없으면 나중에 붙인 서버가 주문 조회를 가로챕니다. 원래 줄로 되돌립니다.
2. **가림 규칙 한 줄 더하기.** `src/agentkit/redact.py`의 `PATTERNS`에 `"주민등록번호": r"\d{6}-\d{7}",`를 더하고 `uv run pytest -q tests/test_redact.py`를 실행합니다. `test_known_misses[000000-0000000]` 하나가 실패합니다. 놓치던 값을 이제 가린다는 뜻입니다. 그 줄을 `test_known_shapes_are_masked`로 옮기면 규칙이 됩니다. 두 파일을 되돌립니다.

## 일부러 단순하게 둔 것

- 배송완료된 주문의 `expected_on`(도착 예정일)을 배송완료일로 봅니다. 도구 결과에 완료일이 따로 없습니다. s25와 s28의 정답은 이 가정 위에 있습니다.
- 로컬 HTTP에는 인증이 없습니다. 127.0.0.1에만 열립니다. 인증은 7장에서 붙입니다.
- 배송 API 키는 하나를 함께 씁니다. 실무에서는 서비스마다 따로 주고 주기적으로 바꿉니다.

## 자주 만나는 오류

| 증상 | 원인 | 해결 |
|---|---|---|
| `Failed to parse JSONRPC message from server` | 표준 출력에 로그를 찍음. 답은 올 수 있음 | `logging`이나 표준 오류로 남깁니다 |
| `SHIPPING_API_KEY를 정해야 시작할 수 있음` | 배송 API만 따로 띄우며 키를 적지 않음 | 환경 변수를 적습니다 |
| 상태가 `server_error`로 끝나고 답이 비어 있음 | 키가 틀리거나 데이터베이스가 없는 등 서버의 예상 밖 오류(Inspector로는 `Error executing tool get_shipment`) | 서버 쪽 표준 오류를 봅니다 |
| `ValueError: 도구 이름이 겹침` | 두 서버가 같은 이름의 도구를 내놓음 | 한쪽 도구의 이름을 바꾸거나 필요한 도구만 고릅니다 |
