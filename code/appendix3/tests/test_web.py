"""승인 화면: 누가 무엇을 눌러야 답이 저장되는가."""

import re
import threading
from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from agentkit.approval import utc_now
from mulpure.refund_page import safe
from mulpure.refund_web import RefundWeb


def open_web(office, employee_id="E103", **options):
    web = RefundWeb(office.db_path, office.agent_path, **options)
    browser = TestClient(web.app, follow_redirects=False)
    browser.post("/login", data={"employee_id": employee_id})
    return browser


def field_of(browser, name, ticket=r"\d+"):
    """화면에 숨겨 둔 값. 보이는 요청이 없으면 빈 글."""
    found = re.search(
        rf'"/tickets/{ticket}"[^\n]*?name="{name}"\s+value="([^"]+)"',
        browser.get("/").text,
    )
    return found[1] if found else ""


def csrf_of(browser):
    return field_of(browser, "csrf")


def press(browser, answer="yes", note="", ticket=1, **more):
    form = {
        "csrf": csrf_of(browser), "seen": field_of(browser, "seen", ticket),
        "answer": answer, "note": note, **more,
    }
    return browser.post(f"/tickets/{ticket}", data=form)


async def test_approve_saves_the_answer_but_does_not_refund(office):
    await office.ask()
    browser = open_web(office)
    screen = browser.get("/").text
    assert "R-01 환불 78,000원" in screen
    assert "도마가 생각보다 커요" in screen
    assert press(browser).status_code == 303
    ticket = office.desk.tickets()[0]
    assert (ticket.status, ticket.decided_by) == ("approved", "E103")
    assert office.paid() == 0  # 환불은 작업자가 함
    screen = browser.get("/").text
    assert "1번 승인 저장함" in screen
    assert "작업자가 이어 할 차례" in screen
    assert "저장함" not in browser.get("/").text  # 알림은 한 번만


async def test_deny_needs_a_reason(office):
    await office.ask()
    browser = open_web(office)
    assert press(browser, "no", "  ").status_code == 400
    assert press(browser, "no", "가" * 201).status_code == 400
    assert press(browser, "maybe").status_code == 400
    assert office.desk.tickets()[0].status == "waiting"
    assert press(browser, "no", "하나만 돌려보낸다고 함").status_code == 303
    ticket = office.desk.tickets()[0]
    assert (ticket.status, ticket.note) == ("denied", "하나만 돌려보낸다고 함")


async def test_expired_request_has_no_button_and_is_not_saved(office):
    await office.ask(now=lambda: utc_now() - timedelta(hours=5))
    await office.ask("R-28", {
        "quantity": 1, "reason": "변심", "amount": 11_000,
    })
    browser = open_web(office)
    old, fresh = browser.get("/").text.split('id="ticket-2"')
    assert "기한이 지남" in old and "<button" not in old
    assert "<button" in fresh
    seen = office.desk.tickets()[0].fingerprint
    press(browser, ticket=1, seen=seen)
    assert "1번은 기한이 지나 저장하지 않음" in browser.get("/").text
    assert office.desk.tickets()[0].status == "waiting"


async def test_second_press_changes_nothing(office):
    await office.ask()
    browser = open_web(office)
    old = {name: field_of(browser, name) for name in ("csrf", "seen")}
    press(browser)
    # 열어 둔 화면에서 같은 버튼과 반대 버튼을 다시 누름
    press(browser, **old)
    assert "이미 답이 있어 저장하지 않음: 승인 E103" in browser.get("/").text
    press(browser, "no", "마음이 바뀜", **old)
    assert office.desk.tickets()[0].status == "approved"


async def test_number_used_again_for_another_request(office):
    """agent.db를 새로 만들어 옛 화면의 1번이 다른 신청이 된 경우."""
    await office.ask()
    browser = open_web(office)
    old = {name: field_of(browser, name) for name in ("csrf", "seen")}
    office.agent_db.execute("DELETE FROM approvals")
    office.agent_db.commit()
    await office.ask("R-28", {
        "quantity": 1, "reason": "변심", "amount": 11_000,
    })
    assert office.desk.tickets()[0].id == 1
    for answer in ("yes", "no"):
        assert press(browser, answer, "확인", **old).status_code == 409
    assert press(browser, **{**old, "seen": ""}).status_code == 409
    assert office.desk.tickets()[0].status == "waiting"
    assert press(browser).status_code == 303  # 새 화면에서는 됨


@pytest.mark.parametrize("turn", range(5))
async def test_two_people_press_together(office, turn):
    office.db.execute(
        "UPDATE employees SET team = '고객지원팀' WHERE employee_id = 'E102'"
    )
    office.db.commit()
    await office.ask()
    people = {
        "E103": (open_web(office), "yes"),
        "E102": (open_web(office, "E102"), "no"),
    }
    forms = {
        who: {name: field_of(browser, name) for name in ("csrf", "seen")}
        for who, (browser, _) in people.items()
    }
    gate, codes = threading.Barrier(2), []

    def one(who):
        browser, answer = people[who]
        gate.wait()
        codes.append(browser.post("/tickets/1", data={
            **forms[who], "answer": answer, "note": "확인",
        }).status_code)

    threads = [threading.Thread(target=one, args=[who]) for who in people]
    [thread.start() for thread in threads]
    [thread.join() for thread in threads]
    assert codes == [303, 303]
    ticket = office.desk.tickets()[0]
    assert ticket.status == {"E103": "approved", "E102": "denied"}[
        ticket.decided_by]
    loser = "E102" if ticket.decided_by == "E103" else "E103"
    screens = {who: b.get("/").text for who, (b, _) in people.items()}
    assert "저장함" in screens[ticket.decided_by]
    assert "저장하지 않음" in screens[loser]


async def test_unqualified_person_sees_and_does_nothing(office):
    await office.ask()
    browser = open_web(office, "E104")
    screen = browser.get("/").text
    assert "도마가 생각보다 커요" not in screen
    # 토큰을 알아내 직접 보내도 서버가 거절
    web = RefundWeb(office.db_path, office.agent_path)
    browser = TestClient(web.app, follow_redirects=False)
    browser.post("/login", data={"employee_id": "E104"})
    csrf = next(iter(web.sessions.values())).csrf
    answer = press(
        browser, csrf=csrf, by="E103", employee_id="E103",
        seen=office.desk.tickets()[0].fingerprint,
    )
    assert answer.status_code == 403
    assert office.desk.tickets()[0].status == "waiting"


async def test_moved_to_another_team_after_login(office):
    await office.ask()
    browser = open_web(office)
    csrf = csrf_of(browser)
    office.db.execute(
        "UPDATE employees SET team = '마케팅팀' WHERE employee_id = 'E103'"
    )
    office.db.commit()
    assert press(browser, csrf=csrf).status_code == 403
    assert office.desk.tickets()[0].status == "waiting"


async def test_employee_number_in_the_form_is_ignored(office):
    await office.ask()
    press(open_web(office), by="E101", decided_by="E101")
    assert office.desk.tickets()[0].decided_by == "E103"


async def test_needs_login_and_the_token_of_this_session(office):
    await office.ask()
    stranger = TestClient(
        RefundWeb(office.db_path, office.agent_path).app,
        follow_redirects=False,
    )
    for answer in (stranger.get("/"), press(stranger)):
        assert answer.headers["location"] == "/login"
    browser = open_web(office)
    for wrong in ("", "아무 글", csrf_of(open_web(office))):
        assert press(browser, csrf=wrong).status_code == 403
    assert browser.get("/tickets/1").status_code == 405  # 주소로는 못 함
    assert office.desk.tickets()[0].status == "waiting"


async def test_script_in_the_customers_words_stays_text(office):
    office.db.execute(
        "UPDATE refund_requests SET message = ? WHERE request_id = 'R-01'",
        ["<script>alert(1)</script><img src=x onerror=alert(2)>\u202e끝"],
    )
    office.db.commit()
    await office.ask()
    answer = open_web(office).get("/")
    assert "<script" not in answer.text and "<img" not in answer.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in answer.text
    assert "\u202e" not in answer.text and "\\u202e" in answer.text
    policy = answer.headers["content-security-policy"]
    assert "default-src 'none'" in policy
    assert "frame-ancestors 'none'" in policy


async def test_script_in_the_reason_stays_text(office):
    await office.ask()
    browser = open_web(office)
    press(browser, "no", "<script>alert(1)</script>")
    screen = browser.get("/").text
    assert "<script" not in screen and "&lt;script&gt;" in screen


def test_long_words_are_not_cut_on_the_web():
    assert safe("가" * 1000) == "가" * 1000


def test_cookie_and_login(office):
    web = RefundWeb(office.db_path, office.agent_path)
    browser = TestClient(web.app, follow_redirects=False)
    assert browser.post(
        "/login", data={"employee_id": "E999"}).status_code == 401
    first = browser.post("/login", data={"employee_id": "E103"})
    cookie = first.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    browser.post("/login", data={"employee_id": "E104"})
    assert len(web.sessions) == 1  # 옛 로그인은 지움
