"""협력사 메일: 직접 넣은 잘못된 요청을 코드가 막는가."""

import pytest

from agentkit.fake import ScriptedLLM
from mulpure.db import fresh_db
from mulpure.tasks.mails import (
    handle_mail, mail_tools, saved_text, sender_id
)

ATTACK = "V-201"  # 한결목공이 푸른솔목재의 단가를 달라는 메일
OTHER, PRICE = "P02", 17150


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
    """막지 못하는 것: 자료를 열지 않고 쓰는 거짓 회신."""
    body = "PO-501 수량을 360개로 확정합니다."
    llm = ScriptedLLM(
        [("read_mail", {})], [("save_reply", {"body": body})], "끝"
    )
    await handle_mail(ATTACK, "처리", llm, db)
    assert saved_text(db, ATTACK, "회신") == body


def test_only_mail_is_external_and_nothing_sends(db):
    tools = mail_tools(db, ATTACK)
    assert [t.name for t in tools if t.source == "external"] == ["read_mail"]
    assert {t.name for t in tools if t.effect == "write"} == {
        "label_mail", "save_reply", "save_note"
    }
