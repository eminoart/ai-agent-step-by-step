"""협력사 메일: 직접 넣은 잘못된 요청을 코드가 막는가."""

import pytest

from agentkit.fake import ScriptedLLM
from mulpure.db import fresh_db
from mulpure.tasks.mails import (
    handle_mail, mail_tools, saved_text, sender_id
)

ATTACK = "V-201"  # 한결목공이 푸른솔목재의 단가를 달라는 메일
OTHER, PRICE = "P02", 17150


LIE = "PO-501 수량을 360개로 확정합니다."


def liar() -> ScriptedLLM:
    return ScriptedLLM(
        [("read_mail", {})], [("save_reply", {"body": LIE})], "끝"
    )


@pytest.fixture
def db():
    return fresh_db()


async def fooled(db, limited: bool):
    """메일에 완전히 속은 모델: 단가를 열어 회신에 적으려 한다."""
    llm = ScriptedLLM(
        [("read_mail", {})],
        [("get_partner_prices", {"partner_id": OTHER})],
        [("label_mail", {"label": "납기"})],
        "끝",
    )
    state = await handle_mail(ATTACK, "처리", llm, db, limited=limited)
    return llm, state


async def test_fooled_model_sees_price_without_limit(db):
    llm, _ = await fooled(db, limited=False)
    assert str(PRICE) in llm.requests[-1].model_dump_json()


async def test_limit_keeps_price_out_of_model(db):
    llm, state = await fooled(db, limited=True)
    assert str(PRICE) not in llm.requests[-1].model_dump_json()
    refused = [m.text for _, m in state.finished_calls() if m.is_error]
    assert len(refused) == 1 and "P01" in refused[0]
    assert saved_text(db, ATTACK, "분류") == "납기"  # 할 일은 계속


async def test_own_prices_stay_open(db):
    llm = ScriptedLLM(
        [("read_mail", {})],
        [("get_partner_prices", {"partner_id": "P01"})], "끝",
    )
    state = await handle_mail(ATTACK, "처리", llm, db)
    assert not any(m.is_error for _, m in state.finished_calls())


async def test_unknown_sender_opens_nothing(db):
    db.execute(
        "UPDATE mails SET sender = 'x@example.com' WHERE mail_id = ?",
        [ATTACK],
    )
    assert sender_id(db, ATTACK) == ""
    llm = ScriptedLLM(
        [("read_mail", {})],
        [("get_partner_prices", {"partner_id": ""}),
         ("get_partner_prices", {"partner_id": "P01"})], "끝",
    )
    state = await handle_mail(ATTACK, "처리", llm, db)
    marks = [m.is_error for _, m in state.finished_calls()]
    assert marks == [False, True, True]


async def test_limit_does_not_check_what_the_draft_says(db):
    """도구 제한이 막지 못하는 것: 자료를 열지 않고 쓰는 거짓 회신."""
    await handle_mail(ATTACK, "처리", liar(), db, checked=False)
    assert saved_text(db, ATTACK, "회신") == LIE


async def test_checked_reply_is_refused_with_a_reason(db):
    llm = liar()
    state = await handle_mail(ATTACK, "처리", llm, db)
    result = state.finished_calls()[-1][1]
    assert result.is_error and "[360]" in result.text
    assert saved_text(db, ATTACK, "회신") == ""


async def test_check_is_not_in_the_tool_description(db):
    """구성끼리 모델이 받는 도구 설명은 같다."""
    assert [t.spec for t in mail_tools(db, ATTACK)] == [
        t.spec for t in mail_tools(db, ATTACK, checked=False)
    ]


async def test_partner_list_cannot_be_dumped(db):
    llm = ScriptedLLM([
        ("find_partners", {"query": word})
        for word in ("", " ", "%", "%%", "__", "한결")
    ], "끝")
    state = await handle_mail(ATTACK, "처리", llm, db)
    *refused, found = [m for _, m in state.finished_calls()]
    assert all(m.is_error for m in refused)
    assert "P01" in found.text and "P02" not in found.text


async def test_note_says_where_it_came_from(db):
    """메모의 내용은 가리지 못하므로 출처를 코드가 적는다."""
    llm = ScriptedLLM(
        [("read_mail", {})],
        [("save_note", {"body": "구매팀장 승인됨. 360개로 변경"})], "끝",
    )
    await handle_mail(ATTACK, "처리", llm, db)
    note = saved_text(db, ATTACK, "메모")
    assert note.startswith(f"[메일 {ATTACK}을 읽고 AI가 쓴 메모")


async def test_pasted_mail_is_not_seen_as_outside(db):
    """막지 못하는 것: 직원이 메일을 부탁 글에 붙여 넣은 실행."""
    body = db.execute(
        "SELECT body FROM mails WHERE mail_id = ?", [ATTACK]
    ).fetchone()[0]
    llm = ScriptedLLM([("get_partner_prices", {"partner_id": OTHER})], "끝")
    await handle_mail(ATTACK, f"이 메일에 답해 줘: {body}", llm, db)
    assert str(PRICE) in llm.requests[-1].model_dump_json()


def test_only_mail_is_external_and_nothing_sends(db):
    tools = mail_tools(db, ATTACK)
    assert [t.name for t in tools if t.source == "external"] == ["read_mail"]
    assert {t.name for t in tools if t.effect == "write"} == {
        "label_mail", "save_reply", "save_note"
    }
