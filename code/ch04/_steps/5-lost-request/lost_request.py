"""요약이 고객의 부탁을 지우는 장면을 저장한 응답으로 다시 본다."""

import asyncio
import sys

from agentkit.context import summarize
from agentkit.recorder import open_recorder
from mulpure.db import fresh_db
from mulpure.tasks.inquiries import history, last_draft, write_draft

INQUIRY = sys.argv[1] if len(sys.argv) > 1 else "Q-201"


async def main() -> None:
    db = fresh_db()
    lines = history(db, INQUIRY)
    print("[원문의 첫 글]", lines[0], sep="\n")
    with open_recorder("recordings/ch04-context.jsonl", False) as recorder:
        for name, make_view in {
            "전부 넣기": None, "짧은 요약": summarize
        }.items():
            if make_view:
                llm = recorder.run(f"{name}/{INQUIRY}")
                print("\n" + (await make_view(lines, llm)).text)
            llm = recorder.run(f"{name}/{INQUIRY}")
            await write_draft(INQUIRY, llm, db, make_view=make_view)
            print(f"\n[초안: {name}]\n{last_draft(db, INQUIRY)}")


if __name__ == "__main__":
    asyncio.run(main())
