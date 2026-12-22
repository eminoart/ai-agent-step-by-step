"""세트의 둘째 발주를 보내기 전에 꺼지고, 그사이 재고가 들어온다.

앞에서 reset, start P-06 --fake부터 첫 발주까지 한 폴더에서 실행한다.
"""

import asyncio
import os
import sys

from mulpure.db import connect
from mulpure.tasks import purchase


async def die_before_sending(self, sku: str, quantity: int, key: str) -> dict:
    print(f"  {key}: 시작만 적고, 보내기 전에 꺼짐", flush=True)
    with connect("mulpure.db") as db:
        db.execute(
            "UPDATE stock SET on_hand = on_hand + 100 WHERE sku = ?", [sku]
        )
    print("  꺼진 사이 창고에 재고가 들어옴", flush=True)
    os._exit(1)  # 뒷정리 없이 바로 끝냄


purchase.Supplier.order = die_before_sending

if __name__ == "__main__":
    sys.argv = ["purchase", "resume", "P-06", "--fake"]
    asyncio.run(purchase.main())
