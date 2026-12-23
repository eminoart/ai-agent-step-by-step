"""Ollama가 도구 정의를 모델에 어떤 글로 보내는지 본다.

내 컴퓨터에 Ollama와 gemma4:e4b가 있어야 한다. 답은 만들지 않는다.
kind와 status만 뽑고, 모델이 쓰는 따옴표 표시 <|"|>는 "로 바꾼다.
_debug_render_only는 공식 문서에 없는 값이라 다른 판에서는 안 될 수 있다.
"""

import re
import sys

import httpx2

sys.path.insert(0, "evals")
from appendix4_local import plain  # noqa: E402
from mulpure.tasks.logs import log_tools  # noqa: E402


def rendered(tool: dict) -> str:
    """도구 하나를 넣은 요청이 모델에 가는 글."""
    reply = httpx2.post(
        "http://127.0.0.1:11434/api/chat", trust_env=False, timeout=900,
        json={
            "model": "gemma4:e4b", "think": False, "stream": False,
            "messages": [{"role": "user", "content": "안녕"}],
            "tools": [{"type": "function", "function": tool}],
            "_debug_render_only": True,
        },
    )
    return reply.raise_for_status().json()["_debug_info"]["rendered_template"]


def main() -> None:
    as_is = log_tools(None)[0].spec.model_dump()
    loose = {**as_is, "parameters": plain(as_is["parameters"])}
    for title, tool in (
        ("그대로 보냄: `Kind | None`이 anyOf로 적힘", as_is),
        ("모양을 풀어 보냄", loose),
    ):
        text = rendered(tool).replace('<|"|>', '"')
        print(f"[{title}]")
        for name in ("kind", "status"):
            print(" ", re.search(name + r":\{.*?\}(?=,)", text)[0])


if __name__ == "__main__":
    main()
