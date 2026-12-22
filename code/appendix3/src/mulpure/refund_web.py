"""승인 화면: 기다리는 환불 요청을 보여 주고 답을 저장한다.

여기서는 환불하지 않는다. 이어 하기는 refund_worker가 한다.
"""

import argparse
import secrets
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import (
    FileResponse, HTMLResponse, RedirectResponse, Response,
)
from starlette.routing import Route

from agentkit.approval import ApprovalDesk, Ticket
from agentkit.claims import Claims
from agentkit.store import RunStore, open_agent_db
from mulpure.db import connect
from mulpure.refund_page import (
    ANSWERS, answered_row, login_page, problem_page, ticket_card,
    tickets_page,
)
from mulpure.tasks.refund_policy import refund_facts

COOKIE = "session"
STYLE = Path(__file__).parent / "refund_web.css"
HEADERS = {
    # 스크립트는 모두 막고, 다른 사이트의 틀 안에 넣지 못하게 함
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; form-action 'self';"
        " base-uri 'none'; frame-ancestors 'none'"
    ),
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
# 직원과 승인 요청을 받아 승인해도 되는지 답한다
Rule = Callable[[dict, Ticket], bool]


@dataclass
class Session:
    """로그인한 사람 하나. 서버에만 있고 브라우저는 번호만 안다."""

    employee_id: str
    csrf: str
    notice: str = ""  # 다음 화면에 한 번 보여 줄 말


def may_approve(employee: dict, ticket: Ticket) -> bool:
    """환불은 고객지원팀이 승인한다. 이 예제에서 정한 규칙."""
    return employee["team"] == "고객지원팀"


class RefundWeb:
    def __init__(
        self,
        db_path: str | Path = "mulpure.db",
        agent_path: str | Path = "agent.db",
        rule: Rule = may_approve,
    ):
        self.db_path = db_path
        self.agent_path = agent_path
        self.rule = rule
        self.sessions: dict[str, Session] = {}
        self.app = Starlette(routes=[
            Route("/", self.show_tickets),
            Route("/login", self.show_login),
            Route("/login", self.login, methods=["POST"]),
            Route("/tickets/{id:int}", self.answer, methods=["POST"]),
            Route("/style.css", lambda _: FileResponse(STYLE)),
        ])

    # 로그인: 실제 회사에서는 사내 로그인으로 바꿀 곳

    async def show_login(self, request: Request) -> Response:
        with closing(connect(self.db_path)) as db:
            rows = db.execute("SELECT * FROM employees").fetchall()
        return page(login_page([dict(row) for row in rows]))

    async def login(self, request: Request) -> Response:
        employee_id = str((await request.form()).get("employee_id", ""))
        if self.employee(employee_id) is None:
            return page(problem_page("없는 사번"), 401)
        self.sessions.pop(request.cookies.get(COOKIE, ""), None)
        number = secrets.token_urlsafe(32)
        self.sessions[number] = Session(
            employee_id, csrf=secrets.token_urlsafe(32)
        )
        answer = RedirectResponse("/", 303)
        # https로 열 때는 secure=True를 더함
        answer.set_cookie(COOKIE, number, httponly=True, samesite="lax")
        return answer

    def session(self, request: Request) -> Session | None:
        return self.sessions.get(request.cookies.get(COOKIE, ""))

    def employee(self, employee_id: str) -> dict | None:
        """권한은 로그인할 때가 아니라 쓸 때마다 다시 읽는다."""
        with closing(connect(self.db_path)) as db:
            row = db.execute(
                "SELECT * FROM employees WHERE employee_id = ?",
                [employee_id],
            ).fetchone()
        return dict(row) if row else None

    # 승인 목록

    async def show_tickets(self, request: Request) -> Response:
        session = self.session(request)
        employee = session and self.employee(session.employee_id)
        if not employee:
            return RedirectResponse("/login", 303)
        notice, session.notice = session.notice, ""
        with closing(open_agent_db(self.agent_path)) as agent_db:
            desk = ApprovalDesk(agent_db)
            waiting = desk.tickets("status = ?", "waiting")
            cards = "".join(
                ticket_card(ticket, desk.now(), session.csrf)
                for ticket in waiting if self.rule(employee, ticket)
            )
            rows = self.answered_rows(desk, employee)
        return page(tickets_page(employee, notice, cards, rows))

    def answered_rows(self, desk: ApprovalDesk, employee: dict) -> str:
        """답이 난 요청과 그 뒤의 진행. 금액은 결제 기록에서 읽는다."""
        store, claims = RunStore(desk.db), Claims(desk.db)
        rows = []
        with closing(connect(self.db_path)) as db:
            for ticket in reversed(desk.tickets("status != 'waiting'")):
                if not self.rule(employee, ticket):
                    continue
                facts = refund_facts(db, ticket.args["request_id"])
                status = store.load(ticket.run_id).status
                if status != "done" and claims.stuck(ticket.run_id):
                    status = "stuck"
                rows.append(
                    answered_row(ticket, status, facts["paid_back"] or 0)
                )
        return "".join(rows)

    # 결정 저장

    async def answer(self, request: Request) -> Response:
        session = self.session(request)
        employee = session and self.employee(session.employee_id)
        if not employee:
            return RedirectResponse("/login", 303)
        form = await request.form()
        if not same(form.get("csrf"), session.csrf):
            return refuse(403, "이 승인 화면에서 누른 것이 아님")
        with closing(open_agent_db(self.agent_path)) as agent_db:
            desk = ApprovalDesk(agent_db)
            ticket_id = request.path_params["id"]
            found = desk.tickets("id = ?", ticket_id)
            if not found or not self.rule(employee, found[0]):
                return refuse(403, "승인할 자격이 없거나 없는 요청")
            if not same(form.get("seen"), found[0].fingerprint):
                return refuse(409, "화면을 연 뒤 요청이 바뀜. 다시 열기")
            answer = form.get("answer")
            note = str(form.get("note", "")).strip()
            problem = answer_problem(answer, note)
            if problem:
                return refuse(400, problem)
            # 사번은 폼이 아니라 로그인에서 온 값
            by = session.employee_id
            done = desk.decide(ticket_id, answer == "yes", by, note)
            session.notice = notice_for(desk, ticket_id, done)
        return RedirectResponse("/", 303)


def answer_problem(answer: object, note: str) -> str:
    if answer not in ("yes", "no"):
        return "승인이나 거절 가운데 하나를 골라야 함"
    if answer == "no" and not note:
        return "거절하는 까닭을 적어야 함"
    if len(note) > 200:
        return "까닭은 200자까지"
    return ""


def notice_for(desk: ApprovalDesk, ticket_id: int, done: bool) -> str:
    """누른 결과를 말로 알린다. 저장되지 않았으면 그 까닭을 적는다."""
    ticket = desk.tickets("id = ?", ticket_id)[0]
    if ticket.status == "waiting":
        return f"{ticket_id}번은 기한이 지나 저장하지 않음"
    word = ANSWERS[ticket.status]
    if not done:
        by = ticket.decided_by
        return f"{ticket_id}번은 이미 답이 있어 저장하지 않음: {word} {by}"
    return f"{ticket_id}번 {word} 저장함. 작업자가 이어 함"


def same(given: object, wanted: str) -> bool:
    return secrets.compare_digest(str(given).encode(), wanted.encode())


def page(html: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(html, status, headers=HEADERS)


def refuse(status: int, text: str) -> HTMLResponse:
    return page(problem_page(text), status)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not Path("mulpure.db").exists():
        raise SystemExit("먼저 실행: python -m mulpure.tasks.refunds reset")
    print(f"승인 화면: http://127.0.0.1:{args.port}", flush=True)
    uvicorn.run(
        RefundWeb().app, host="127.0.0.1", port=args.port,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
