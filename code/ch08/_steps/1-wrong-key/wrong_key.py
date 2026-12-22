"""멱등성 키를 모델의 요청 번호로 만들면 생기는 일."""

import asyncio

from agentkit.effects import NoAnswer, idempotency_key
from agentkit.fake import ScriptedLLM
from agentkit.loop import make_dispatch, run_agent
from agentkit.tools import failed
from mulpure.access_office import bound_socket, serve
from mulpure.db import fresh_db
from mulpure.supplier_api import SupplierDesk
from mulpure.tasks.purchase import (
    Supplier, new_purchase, order_key, purchase_tools
)

ORDER = ("place_order", {"sku": "MP-1017", "quantity": 200})


async def order_with(name: str, key_of) -> None:
    desk = SupplierDesk(faults={"MP-1017": ["after"]})
    sock = bound_socket()
    supplier = Supplier(f"http://127.0.0.1:{sock.getsockname()[1]}")
    tools = purchase_tools(fresh_db(), supplier)
    inner = make_dispatch(tools)

    async def dispatch(call, state):
        key = key_of(call, state)
        print(f"  키 {key}")
        idempotency_key.set(key)
        try:
            return await inner(call, state)
        except NoAnswer:
            return failed("시간 초과")

    # 시간 초과를 보고 같은 발주를 스스로 다시 요청하는 모델
    llm = ScriptedLLM([ORDER], [ORDER], "결론: 발주함")
    print(name)
    async with serve(desk.app, sock):
        await run_agent(new_purchase("P-01"), llm, tools, dispatch)
    for order in desk.orders():
        print(f"  협력사: {order['order_no']}번 {order['sku']}"
              f" {order['quantity']}개")


async def main() -> None:
    await order_with(
        "모델의 요청 번호로 만든 키",
        lambda call, state: f"{state.meta['run_id']}/{call.id}",
    )
    await order_with("발주 묶음과 상품으로 만든 키", order_key)


if __name__ == "__main__":
    asyncio.run(main())
