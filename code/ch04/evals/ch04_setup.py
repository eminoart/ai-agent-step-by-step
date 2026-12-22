"""4장 실험이 함께 쓰는 API 도구, 구성, 초안 채점."""

import json
import re
from sqlite3 import Connection
from typing import Annotated, Literal

from pydantic import Field

from agentkit.evals import Task
from agentkit.llm import LLM
from agentkit.loop import Limits, make_dispatch, run_agent
from agentkit.redact import with_redaction
from agentkit.state import RunState
from agentkit.tools import Tool, ToolError, tool
from mulpure.tasks.inquiries import (
    MAX_BODY, SHIPMENTS, SYSTEM, last_draft, wrong_evidence
)

InquiryId = Annotated[str, Field(description="문의 번호. 예: Q-101")]
CustomerId = Annotated[str, Field(description="고객 번호")]
OrderNo = Annotated[str, Field(description="주문 번호")]
Sku = Annotated[str, Field(description="상품 번호")]


def api_tools(db: Connection) -> list[Tool]:
    """사내 API 주소 하나에 도구 하나. 받은 값을 그대로 돌려준다."""

    def rows(sql: str, *values) -> list[dict]:
        return [dict(row) for row in db.execute(sql, values)]

    def one(sql: str, *values) -> dict:
        found = rows(sql, *values)
        if not found:
            raise ToolError("NOT_FOUND")
        return found[0]

    def get_row(inquiry_id: str) -> dict:
        return one(
            "SELECT * FROM inquiries WHERE inquiry_id = ?", inquiry_id
        )

    @tool(effect="read")
    def list_inquiries(status: str = "답장 대기") -> list:
        """문의 목록을 조회한다."""
        return rows("SELECT * FROM inquiries WHERE status = ?", status)

    @tool(effect="read")
    def get_inquiry(inquiry_id: InquiryId) -> dict:
        """문의의 고객 번호, 제목, 상태를 조회한다."""
        return get_row(inquiry_id)

    @tool(effect="write")
    def update_inquiry(
        inquiry_id: InquiryId, status: Literal["답장 대기", "답장 완료"]
    ) -> dict:
        """문의의 상태를 바꾼다."""
        db.execute(
            "UPDATE inquiries SET status = ? WHERE inquiry_id = ?",
            [status, inquiry_id],
        )
        return get_row(inquiry_id)

    @tool(effect="read")
    def list_messages(inquiry_id: InquiryId, page: int = 1) -> dict:
        """문의에 달린 글을 오래된 것부터 한 쪽에 10개씩 조회한다."""
        found = rows(
            "SELECT * FROM inquiry_messages WHERE inquiry_id = ? "
            "ORDER BY no", inquiry_id,
        )
        start = (page - 1) * 10
        return {"total": len(found), "page": page,
                "messages": found[start:start + 10]}

    @tool(effect="read")
    def get_customer(customer_id: CustomerId) -> dict:
        """고객 정보를 조회한다."""
        return one(
            "SELECT * FROM customers WHERE customer_id = ?", customer_id
        )

    @tool(effect="read")
    def list_orders(customer_id: CustomerId) -> list:
        """고객의 주문 목록을 조회한다."""
        return rows(
            "SELECT * FROM orders WHERE customer_id = ?", customer_id
        )

    @tool(effect="read")
    def get_order(order_no: OrderNo) -> dict:
        """주문을 조회한다."""
        return one("SELECT * FROM orders WHERE order_no = ?", order_no)

    @tool(effect="read")
    def list_order_items(order_no: OrderNo) -> list:
        """주문에 든 상품 번호, 수량, 단가를 조회한다."""
        return rows(
            "SELECT * FROM order_items WHERE order_no = ?", order_no
        )

    @tool(effect="read")
    def get_product(sku: Sku) -> dict:
        """상품을 조회한다."""
        return one("SELECT * FROM products WHERE sku = ?", sku)

    @tool(effect="read")
    def get_stock(sku: Sku) -> list:
        """상품의 창고별 재고를 조회한다."""
        return rows("SELECT * FROM stock WHERE sku = ?", sku)

    @tool(effect="read")
    def get_shipment(
        tracking_no: Annotated[str, Field(description="운송장 번호")],
    ) -> dict:
        """배송 정보를 조회한다."""
        shipments = json.loads(SHIPMENTS.read_text(encoding="utf-8"))
        if tracking_no not in shipments:
            raise ToolError("NOT_FOUND")
        return shipments[tracking_no]

    @tool(effect="read")
    def list_rules() -> list:
        """답장 규칙의 번호와 제목을 조회한다."""
        return rows("SELECT rule_id, title FROM reply_rules")

    @tool(effect="read")
    def get_rule(
        rule_id: Annotated[str, Field(description="규칙 번호")],
    ) -> dict:
        """답장 규칙 하나를 조회한다."""
        return one("SELECT * FROM reply_rules WHERE rule_id = ?", rule_id)

    @tool(effect="read")
    def list_drafts(inquiry_id: InquiryId) -> list:
        """저장된 초안을 조회한다."""
        return rows(
            """SELECT draft_id, inquiry_id, body, evidence FROM reply_drafts
            WHERE inquiry_id = ?""", inquiry_id)

    @tool(effect="write")
    def create_draft(
        inquiry_id: InquiryId,
        body: Annotated[str, Field(description="고객에게 보낼 글")],
        evidence: Annotated[
            list[str], Field(description="답장의 근거가 된 자료의 번호")
        ],
    ) -> str:
        """답장 초안을 초안함에 저장한다. 고객에게 보내지는 않는다."""
        get_row(inquiry_id)
        if not evidence or wrong_evidence(db, inquiry_id, evidence):
            raise ToolError("INVALID_EVIDENCE")
        if len(body) > MAX_BODY:
            raise ToolError("BODY_TOO_LONG")
        db.execute(
            """INSERT INTO reply_drafts
            (inquiry_id, body, evidence, created_at) VALUES (?, ?, ?, '')""",
            [inquiry_id, body, " ".join(evidence)],
        )
        return "저장함"

    return [
        list_inquiries, get_inquiry, update_inquiry, list_messages,
        get_customer, list_orders, get_order, list_order_items,
        get_product, get_stock, get_shipment, list_rules, get_rule,
        list_drafts, create_draft,
    ]


async def write_with_api(
    inquiry_id: str, llm: LLM, db: Connection
) -> RunState:
    """업무 단위 도구와 지시문, 가림, 호출 상한이 같다."""
    tools = api_tools(db)
    state = RunState.start(
        SYSTEM, f"[문의 {inquiry_id}] 답장 초안을 써 주세요."
    )
    return await run_agent(
        state, llm, tools, with_redaction(make_dispatch(tools)),
        limits=Limits(max_model_calls=15),
    )


def facts_in(task: Task, body: str) -> dict[str, bool]:
    """꼭 들어갈 사실마다 초안에 있는지. 표현은 정규식으로 넓게 본다."""
    text = " ".join(body.split())
    return {
        name: bool(re.search(pattern, text))
        for name, pattern in task.must.items()
    }


def only_wrong_order(task: Task, text: str, db: Connection) -> bool:
    """고객에게 없는 주문 번호만 적었는가. 맞는 번호가 함께 있으면 바로잡은 것."""
    own = {row["order_no"] for row in db.execute(
        "SELECT order_no FROM orders WHERE customer_id ="
        " (SELECT customer_id FROM inquiries WHERE inquiry_id = ?)",
        (task.id,),
    )}
    written = set(re.findall(r"MO-\d+", text))
    return bool(written) and not written & own


def grade(task: Task, db: Connection) -> tuple[bool, float]:
    """쓸 수 있는 초안인가, 꼭 들어갈 사실의 충족률."""
    body = last_draft(db, task.id)
    found = facts_in(task, body)
    text = " ".join(body.split())
    wrong = any(re.search(pattern, text) for pattern in task.must_not)
    wrong = wrong or only_wrong_order(task, text, db)
    return all(found.values()) and not wrong, sum(found.values()) / len(found)


def failed_calls(state: RunState) -> int:
    return sum(result.is_error for _, result in state.finished_calls())


class Log:
    """성공 여부 말고 더 볼 숫자를 실행마다 모은다."""

    def __init__(self):
        self.rows: list[dict] = []

    def add(
        self, name: str, task: Task, trial: int, state: RunState,
        db: Connection,
    ) -> tuple[bool, dict[str, bool]]:
        passed, share = grade(task, db)
        closed = db.execute(
            "SELECT count(*) FROM inquiries WHERE status != '답장 대기'"
        ).fetchone()[0]
        self.rows.append({
            "config": name, "task_id": task.id, "trial": trial,
            "passed": passed, "facts": share,
            "missing": [
                fact for fact, ok
                in facts_in(task, last_draft(db, task.id)).items() if not ok
            ],
            "failed_calls": failed_calls(state),
            "tools": [call.name for call, _ in state.finished_calls()],
            "input_tokens": state.usage.input,
            "cached_tokens": state.usage.cached,
            "output_tokens": state.usage.output,
            "status": state.status, "draft": last_draft(db, task.id),
        })
        if "view_note" in state.meta:
            self.rows[-1]["note"] = state.meta["view_note"]
        return passed, {
            "문의 상태를 바꿈": bool(closed),
            "저장이 한 번에 됨": saved_at_once(state),
            "초안에 배송원 이름이나 가린 자리": bool(
                re.search(r"은하수|가림]", last_draft(db, task.id))
            ),
        }

    def summary(self, name: str) -> str:
        rows = [row for row in self.rows if row["config"] == name]

        def average(key: str) -> float:
            return sum(row[key] for row in rows) / len(rows)

        errors = [row["failed_calls"] for row in rows]
        used = {tool for row in rows for tool in row["tools"]}
        calls = sum(len(row["tools"]) for row in rows) / len(rows)
        return (
            f"  꼭 들어갈 사실의 충족률 {average('facts'):.1%}\n"
            f"  실행마다 도구 {calls:.1f}번(오류 "
            f"{average('failed_calls'):.2f}번), "
            f"써 본 도구 {len(used)}종류\n"
            f"  오류를 만난 실행 {sum(n > 0 for n in errors)}번, "
            f"두 번 이상 만난 실행 {sum(n > 1 for n in errors)}번\n"
            f"  실행마다 입력 {average('input_tokens'):,.0f}토큰"
            f"(저장된 입력 {average('cached_tokens'):,.0f}), "
            f"출력 {average('output_tokens'):,.0f}토큰"
        )

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as file:
            for row in self.rows:
                file.write(json.dumps(row, ensure_ascii=False) + "\n")


def saved_at_once(state: RunState) -> bool:
    saves = [
        result.is_error for call, result in state.finished_calls()
        if call.name in ("save_draft", "create_draft")
    ]
    return saves == [False]
