"""4장: 고객 문의에 답장 초안 쓰기."""

import argparse
import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Sequence
from datetime import date, datetime, time, timedelta
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated, Literal

from pydantic import Field

import mulpure
from agentkit.context import View
from agentkit.llm import LLM
from agentkit.loop import Limits, Prepare, Watch, make_dispatch, run_agent
from agentkit.recorder import ask_llm
from agentkit.redact import redact, with_redaction
from agentkit.state import RunState
from agentkit.tools import Tool, ToolError, tool
from mulpure.db import fresh_db
from mulpure.tasks.stock import show_step

SHIPMENTS = Path(mulpure.__file__).parent / "data" / "shipments.json"
STATES = {
    "IN_TRANSIT": "배송중", "DELAYED": "배송 지연",
    "DELIVERED": "배송완료", "RETURNED": "반품 회수 끝",
}
Topic = Literal["배송", "취소", "반품", "파손", "포장", "대량 구매"]
MAX_BODY = 500

SYSTEM = f"""\
너는 물푸레살림 고객지원팀 상담원이 보낼 답장의 초안을 쓴다.
오늘은 {mulpure.TODAY} 월요일이고 지금은 오전 10시다.
- 문의 이력, 주문, 답장 규칙을 도구로 확인하고, 확인한 내용으로만 쓴다.
- 고객의 마지막 글에 답한다. 고객이 앞에서 부탁한 것 가운데 아직 지켜야
  할 것이 있으면 답장에 다시 적어 확인해 준다.
- 규칙에 조건, 기한, 금액이 있으면 답장에 적는다.
- 확인되지 않는 것은 약속하지 않고 확인되지 않는다고 적는다.
- 날짜는 '1월 31일'처럼 적는다.
초안을 저장하면 일이 끝난다. 취소나 변경 같은 처리와 보내는 일은 상담원이
한다. 네가 처리했다고 적지 않는다."""


def history(db: Connection, inquiry_id: str) -> list[str]:
    """문의 이력을 한 줄에 글 하나씩. 개인정보는 여기서 가린다."""
    rows = db.execute(
        "SELECT * FROM inquiry_messages WHERE inquiry_id = ? ORDER BY no",
        [inquiry_id],
    )
    return [
        f"#{r['no']} {r['sent_on']} {r['sender']}: {one_line(r['text'])}"
        for r in rows
    ]


def order_facts(db: Connection, order_no: str, judged: bool) -> dict:
    """답장에 필요한 주문, 상품, 배송을 한 번에 모은다."""
    order = db.execute(
        "SELECT * FROM orders WHERE order_no = ?", [order_no]
    ).fetchone()
    items = db.execute(
        """SELECT name, option_name, quantity, unit_price
        FROM order_items JOIN products USING (sku) WHERE order_no = ?""",
        [order_no],
    )
    facts = {
        "order_no": order_no, "ordered_on": order["ordered_on"],
        "status": order["status"], "items": [dict(i) for i in items],
    }
    if order["tracking_no"]:
        facts["shipment"] = shipment_facts(
            order["tracking_no"], judged
        )
    return facts


def shipment_facts(tracking_no: str, judged: bool) -> dict | str:
    shipments = json.loads(SHIPMENTS.read_text(encoding="utf-8"))
    if tracking_no not in shipments:
        return "운송장이 아직 등록되지 않아 도착 예정일을 알 수 없음"
    data = shipments[tracking_no]
    day = "arrived_on" if data["state"] == "DELIVERED" else "expected_on"
    facts = {
        "status": STATES[data["state"]], day: data["eta"],
        "memo": data["memo"],
    }
    # 기한 계산은 모델 대신 코드가 함
    if judged and data["state"] in ("IN_TRANSIT", "DELAYED"):
        facts["memo_change"] = memo_change(date.fromisoformat(data["eta"]))
    return facts


def memo_change(expected_on: date) -> str:
    until = datetime.combine(expected_on - timedelta(days=1), time(18))
    word = "까지 가능" if mulpure.NOW <= until else "에 끝나 지금은 불가"
    return f"{until.month}월 {until.day}일 18시{word}"


def find_rules(db: Connection, topic: str, linked: bool) -> list[dict]:
    """주제의 규칙. linked면 그 규칙이 가리키는 규칙까지."""
    rows = [dict(row) for row in db.execute(
        "SELECT rule_id, topic, title, text FROM reply_rules"
    )]
    found = [row for row in rows if row["topic"] == topic]
    if linked:
        named = set(re.findall(r"R-\d+", " ".join(r["text"] for r in found)))
        found += [r for r in rows if r["rule_id"] in named and r not in found]
    return [
        {key: row[key] for key in ("rule_id", "title", "text")}
        for row in found
    ]


def inquiry_tools(
    db: Connection,
    inquiry_id: str,
    view: str,
    helpful: bool = True,
    judged: bool = True,
) -> list[Tool]:
    """문의 하나에 묶인 도구. 문의와 고객 번호는 코드가 정한다.

    helpful은 고칠 방법을 적은 오류, judged는 기한 계산과 이어진
    규칙까지 담은 결과. 실험에서 끄고 비교한다.
    """
    customer_id = db.execute(
        "SELECT customer_id FROM inquiries WHERE inquiry_id = ?",
        [inquiry_id],
    ).fetchone()["customer_id"]
    order_nos = [row["order_no"] for row in db.execute(
        "SELECT order_no FROM orders WHERE customer_id = ?", [customer_id]
    )]

    def error(code: str, advice: str) -> ToolError:
        return ToolError(advice if helpful else code)

    @tool(effect="read")
    def read_inquiry() -> str:
        """지금 답할 문의에서 고객과 상담원이 주고받은 글을 읽는다."""
        return view

    @tool(effect="read")
    def look_up_orders(
        order_no: Annotated[
            str | None, Field(description="주문 번호. 비우면 모든 주문")
        ] = None,
    ) -> dict:
        """이 고객의 주문을 상품, 배송 상태, 도착일과 함께 본다."""
        if order_no is None:
            return {"orders": [
                order_facts(db, no, judged) for no in order_nos
            ]}
        if order_no not in order_nos:
            raise error("NOT_FOUND", (
                f"이 고객에게 {order_no} 주문은 없음. "
                f"있는 주문: {', '.join(order_nos)}. "
                "order_no를 비우면 상품 이름까지 볼 수 있음"
            ))
        return {"orders": [order_facts(db, order_no, judged)]}

    @tool(effect="read")
    def get_reply_rules(topic: Topic) -> dict:
        """주제에 맞는 답장 규칙의 원문을 모두 본다."""
        return {"rules": find_rules(db, topic, linked=judged)}

    @tool(effect="write")
    def save_draft(
        body: Annotated[str, Field(description="고객에게 보낼 글")],
        evidence: Annotated[
            list[str], Field(description="답장의 근거가 된 자료의 번호")
        ],
    ) -> str:
        """답장 초안을 초안함에 저장한다. 고객에게 보내지는 않는다."""
        wrong = wrong_evidence(db, inquiry_id, evidence)
        if wrong or not evidence:
            raise error("INVALID_EVIDENCE", (
                f"근거로 쓸 수 없는 값: {', '.join(wrong) or '비어 있음'}. "
                "주문은 MO-26001, 규칙은 R-01, 문의 글은 #1처럼 번호만 적기"
            ))
        if len(body) > MAX_BODY:
            raise error("BODY_TOO_LONG", (
                f"답장이 {len(body)}자. {MAX_BODY}자까지 줄여서 다시 저장"
            ))
        db.execute(
            """INSERT INTO reply_drafts
            (inquiry_id, body, evidence, created_at) VALUES (?, ?, ?, ?)""",
            [inquiry_id, body, " ".join(evidence), mulpure.NOW.isoformat()],
        )
        db.commit()  # 없으면 파일을 닫을 때 초안이 사라짐
        return "저장함"

    return [read_inquiry, look_up_orders, get_reply_rules, save_draft]


def wrong_evidence(
    db: Connection, inquiry_id: str, evidence: Sequence[str]
) -> list[str]:
    """실제로 있는 번호인지만 본다. 내용이 맞는지는 보지 않는다."""
    known = {row[0] for row in db.execute(
        """SELECT rule_id FROM reply_rules
        UNION SELECT '#' || no FROM inquiry_messages
            WHERE inquiry_id = :id
        UNION SELECT order_no FROM orders JOIN inquiries
            USING (customer_id) WHERE inquiry_id = :id
        UNION SELECT tracking_no FROM orders JOIN inquiries
            USING (customer_id) WHERE inquiry_id = :id""",
        {"id": inquiry_id},
    )}
    return [item for item in evidence if item not in known]


async def write_draft(
    inquiry_id: str,
    llm: LLM,
    db: Connection,
    make_view: Callable[[list[str], LLM], Awaitable[View]] | None = None,
    helpful: bool = True,
    judged: bool = True,
    system: str = SYSTEM,
    prepare: Prepare | None = None,
    max_same_calls: int = 2,
    watch: Watch | None = None,
) -> RunState:
    lines = history(db, inquiry_id)
    view = View("\n".join(lines))
    if make_view:
        view = await make_view(lines, llm)
    tools = inquiry_tools(db, inquiry_id, view.text, helpful, judged)
    state = RunState.start(
        system, f"[문의 {inquiry_id}] 답장 초안을 써 주세요.",
        inquiry_id=inquiry_id,
    )
    state.usage, state.model_calls = view.usage, view.model_calls
    if view.note:
        state.meta["view_note"] = view.note
    return await run_agent(
        state, llm, tools, with_redaction(make_dispatch(tools)),
        limits=Limits(max_model_calls=15, max_same_calls=max_same_calls),
        watch=watch, prepare=prepare,
    )


def one_line(text: str) -> str:
    """개인정보를 가리고, 줄을 바꿔 다른 사람의 글처럼 꾸미지 못하게."""
    return redact(" ".join(text.split()))


def last_draft(db: Connection, inquiry_id: str) -> str:
    row = db.execute(
        """SELECT body FROM reply_drafts WHERE inquiry_id = ?
        ORDER BY draft_id DESC""",
        [inquiry_id],
    ).fetchone()
    return row["body"] if row else ""


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("inquiry_id")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    db = fresh_db()
    llm = ask_llm("recordings/ch04-ask.jsonl", args.inquiry_id, args.live)
    await write_draft(args.inquiry_id, llm, db, watch=show_step)
    print(f"\n[초안함]\n{last_draft(db, args.inquiry_id)}")


if __name__ == "__main__":
    asyncio.run(main())
