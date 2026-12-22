"""모델 없이 도구를 직접 불러, 모델이 받을 글을 본다."""

import asyncio
import json

from mulpure.db import fresh_db
from mulpure.tasks.inquiries import inquiry_tools

CALLS = [
    ("Q-102", "look_up_orders", {"order_no": "MO-26050"}),
    ("Q-102", "save_draft", {"body": "답장", "evidence": ["주문 정보"]}),
    ("Q-119", "look_up_orders", {"order_no": "MO-26009"}),
    ("Q-105", "get_reply_rules", {"topic": "취소"}),
]


async def main() -> None:
    db = fresh_db()
    for inquiry_id, name, args in CALLS:
        tools = {t.name: t for t in inquiry_tools(db, inquiry_id, "")}
        result = await tools[name].run(args)
        text = result.text
        if not result.is_error:
            text = json.dumps(json.loads(text), ensure_ascii=False, indent=1)
        print(f"{name} {args}\n{text}\n")


if __name__ == "__main__":
    asyncio.run(main())
