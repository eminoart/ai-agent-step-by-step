"""승인 화면의 HTML. 밖에서 온 글은 모두 safe()를 지난다."""

from collections.abc import Sequence
from datetime import datetime
from html import escape

from agentkit.approval import Ticket
from agentkit.approve import visible
from mulpure.tasks.refund_policy import RefundArgs

ANSWERS = {
    "approved": "승인", "used": "승인", "denied": "거절", "void": "무효"
}
PROGRESS = {
    "done": "끝남",
    "needs_approval": "작업자가 이어 할 차례",
    "running": "이어 하는 중",
    "approval_used": "멈춤. 결제 기록을 사람이 확인",
    "stuck": "3번 실패해 멈춤. 사람이 확인",
}


def safe(text: object) -> str:
    """HTML로 읽힐 글자와 화면을 속이는 글자를 표기로 바꾼다."""
    return escape(visible(str(text), full=True))


def layout(body: str) -> str:
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>환불 승인</title>
<link rel="stylesheet" href="/style.css">
</head>
<body><main>{body}</main></body>
</html>"""


def login_page(employees: Sequence[dict]) -> str:
    options = "".join(
        f'<option value="{safe(row["employee_id"])}">'
        f'{safe(row["employee_id"])} {safe(row["name"])}'
        f' ({safe(row["team"])})</option>'
        for row in employees
    )
    return layout(f"""
<h1>모의 로그인</h1>
<p>실제 회사에서는 이 자리를 사내 로그인이 대신합니다.</p>
<form method="post" action="/login">
<select name="employee_id" aria-label="사번">{options}</select>
<button>로그인</button>
</form>""")


def ticket_card(ticket: Ticket, now: datetime, csrf: str) -> str:
    """승인하는 사람이 보는 요청 하나."""
    args = RefundArgs.model_validate(ticket.args)
    checks = "".join(
        f"<li>{safe(line.strip())}</li>"
        for line in ticket.reason.split("\n")
    )
    left = int((ticket.expires_at - now).total_seconds() // 60)
    return f"""
<article id="ticket-{ticket.id}">
<h3>{ticket.id}번. {safe(args.request_id)} 환불 {args.amount:,}원</h3>
<p>{args.quantity}개, {safe(args.reason)}</p>
<ul>{checks}</ul>
<p class="small">정책 {safe(ticket.policy_version)}판,
남은 시간 {left // 60}시간 {left % 60}분</p>
{answer_forms(ticket, csrf) if left >= 0 else "<p>기한이 지남</p>"}
</article>"""


def answer_forms(ticket: Ticket, csrf: str) -> str:
    """까닭 칸에서 Enter를 눌러도 승인되지 않게 폼을 나눈다."""
    start = (
        f'<form method="post" action="/tickets/{ticket.id}">'
        f'<input type="hidden" name="csrf" value="{safe(csrf)}">'
        '<input type="hidden" name="seen"'
        f' value="{safe(ticket.fingerprint)}">'
    )
    return f"""
{start}<button name="answer" value="yes">승인</button></form>
{start}<input name="note" maxlength="200" required
 placeholder="거절하는 까닭" aria-label="거절하는 까닭">
<button name="answer" value="no">거절</button></form>"""


def answered_row(ticket: Ticket, run_status: str, paid: int) -> str:
    progress = PROGRESS.get(run_status, f"멈춤: {run_status}")
    if ticket.status == "void":
        progress = "이 요청으로는 실행하지 않음"
    cells = [
        f"{ticket.id}번", ticket.args["request_id"],
        ANSWERS[ticket.status], ticket.decided_by, ticket.note,
        progress, f"{paid:,}원",
    ]
    return "<tr>" + "".join(f"<td>{safe(c)}</td>" for c in cells) + "</tr>"


def tickets_page(
    employee: dict, notice: str, cards: str, rows: str
) -> str:
    return layout(f"""
<header><h1>환불 승인</h1>
<p>{safe(employee["name"])} ({safe(employee["team"])})
<a href="/login">다른 사번으로</a></p></header>
{f'<p class="notice" role="status">{safe(notice)}</p>' if notice else ""}
<h2>기다리는 요청</h2>
{cards or "<p>승인할 수 있는 요청이 없습니다.</p>"}
<h2>답한 요청</h2>
<table><tr><th>번호</th><th>신청</th><th>답</th><th>사번</th>
<th>까닭</th><th>진행</th><th>환불한 금액</th></tr>{rows}</table>
<p><a href="/">새로 고침</a></p>""")


def problem_page(text: str) -> str:
    return layout(
        f'<h1>처리하지 않음</h1><p>{safe(text)}</p>'
        '<p><a href="/">목록으로</a></p>'
    )
