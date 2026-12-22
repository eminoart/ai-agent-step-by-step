"""설치 확인: uv run python -m agentkit.check [--live]"""

import argparse
import asyncio
import platform
from importlib.metadata import version
from pathlib import Path

from agentkit.llm import Message, Request
from agentkit.recorder import open_recorder
from mulpure.db import fresh_db

RECORDING = Path("recordings/check.jsonl")
QUESTION = Request(
    messages=[Message(role="user", text="'준비됨' 세 글자만 답해.")]
)


def check_versions() -> str:
    names = ("google-genai", "mcp", "pydantic")
    packages = [f"{name} {version(name)}" for name in names]
    return ", ".join([f"Python {platform.python_version()}", *packages])


async def check_model(live: bool) -> str:
    with open_recorder(RECORDING, live) as recorder:
        reply = await recorder.run("check").ask(QUESTION)
    return f"{reply.model}: {reply.message.text.strip()}"


def check_database() -> str:
    db = fresh_db("mulpure.db")
    counts = []
    for table in ("products", "stock"):
        count = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        counts.append(f"{table} {count}행")
    db.close()
    return ", ".join(counts)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    live = parser.parse_args().live

    print("버전:", check_versions())
    if live:
        print("새로 부르기:", await check_model(live=True))
    else:
        print("새로 부르기: 건너뜀(--live를 붙이면 확인)")
    print("다시 보기:", await check_model(live=False))
    print("데이터베이스:", check_database())


if __name__ == "__main__":
    asyncio.run(main())
