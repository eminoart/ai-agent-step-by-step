"""API를 그대로 옮긴 도구와 업무 단위 도구를 나란히 본다."""

import json
import sys

sys.path.insert(0, "evals")
from ch04_setup import api_tools

from mulpure.db import fresh_db
from mulpure.tasks.inquiries import inquiry_tools

db = fresh_db()
for title, tools in {
    "API 그대로": api_tools(db),
    "업무 단위": inquiry_tools(db, "Q-105", "이력"),
}.items():
    size = len(json.dumps(
        [tool.spec.model_dump() for tool in tools], ensure_ascii=False
    ))
    print(f"{title}: 도구 {len(tools)}개, 설명 {size:,}자")
    for tool in tools:
        names = ", ".join(tool.spec.parameters["properties"]) or "없음"
        print(f"  {tool.name}({names}) - {tool.spec.description}")
