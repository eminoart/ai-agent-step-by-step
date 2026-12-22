"""협력사가 발주를 받은 바로 뒤에 우리 프로그램을 정말로 죽인다.

앞에서 reset, start, approve까지 한 폴더에서 실행한다.
"""

import asyncio
import os
import sys

from mulpure.tasks import purchase


async def order_and_die(self, sku: str, quantity: int, key: str) -> dict:
    answer = await real_order(self, sku, quantity, key)
    print(f"  협력사가 답함: {answer}. 적기 전에 꺼짐", flush=True)
    os._exit(1)  # 뒷정리 없이 바로 끝냄


real_order = purchase.Supplier.order
purchase.Supplier.order = order_and_die

if __name__ == "__main__":
    sys.argv = ["purchase", "resume", "P-01", *sys.argv[1:]]
    asyncio.run(purchase.main())
