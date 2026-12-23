"""직접 쓴 규칙을 승인 화면에 끼우고 세 사람이 눌러 본다."""

import asyncio
import re
import tempfile
from pathlib import Path

from starlette.testclient import TestClient

from agentkit.approval import ApprovalDesk
from agentkit.fake import ScriptedLLM
from agentkit.store import RunStore, open_agent_db
from mulpure.db import fresh_db
from mulpure.my_rule import my_rule
from mulpure.refund_web import RefundWeb
from mulpure.tasks.refunds import new_refund, process_refund

REQUESTS = {
    "R-01": {"quantity": 2, "reason": "변심", "amount": 78_000},
    "R-23": {"quantity": 5, "reason": "변심", "amount": 284_000},
}


async def ask_refunds(folder: Path) -> None:
    db = fresh_db(folder / "mulpure.db")
    agent_db = open_agent_db(folder / "agent.db")
    for request_id, args in REQUESTS.items():
        call = ("refund", {"request_id": request_id, **args})
        await process_refund(
            new_refund(request_id), ScriptedLLM([call]), db,
            ApprovalDesk(agent_db), watch=RunStore(agent_db).watcher(),
        )


def press(web: RefundWeb, employee_id: str) -> None:
    with TestClient(web.app) as browser:
        browser.post("/login", data={"employee_id": employee_id})
        seen = re.findall(r'id="ticket-(\d+)"', browser.get("/").text)
        print(f"{employee_id}: 보이는 요청 {', '.join(seen) or '없음'}")
        csrf = next(iter(web.sessions.values())).csrf
        desk = ApprovalDesk(open_agent_db(web.agent_path))
        for ticket in desk.tickets():  # 버튼이 안 보이는 요청도 보내 봄
            answer = browser.post(
                f"/tickets/{ticket.id}", data={
                    "csrf": csrf, "seen": ticket.fingerprint,
                    "answer": "yes",
                },
                follow_redirects=False,
            )
            word = "받음" if answer.status_code == 303 else "거절함"
            print(f"  {ticket.id}번 승인을 보냄: 서버가 {word}")


for person in ("E104", "E103", "E101"):
    # Windows는 아직 열린 데이터베이스 파일을 지우지 못한다
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as name:
        asyncio.run(ask_refunds(Path(name)))
        press(RefundWeb(
            Path(name) / "mulpure.db", Path(name) / "agent.db", my_rule
        ), person)
