"""야간 접수의 규칙: 묶기, 호출해도 되는 때, 이미 부른 장애."""

import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from sqlite3 import Connection, Row

from agentkit.llm import ToolCall
from agentkit.policy import Decision, Policy
from agentkit.redact import redact
from agentkit.state import RunState

VERSION = "night-1"
WORSE = 5  # 지시문의 긴급 기준과 같은 배수
WITHIN = timedelta(minutes=60)  # 이 안에 부른 장애는 다시 깨우지 않음


def current_label(db: Connection, report_id: str) -> Row | None:
    return db.execute(
        """SELECT * FROM labels WHERE report_id = ?
        ORDER BY label_id DESC LIMIT 1""", [report_id],
    ).fetchone()


def must_call(label: Row | None) -> bool:
    """분류가 없거나, 긴급이거나, 확신이 없으면 사람을 부른다."""
    return (
        label is None or label["severity"] == "긴급" or not label["sure"]
    )


def call_of(db: Connection, report_id: str) -> Row | None:
    """이 접수의 장애로 부른 기록. 멈췄다는 알림은 세지 않는다."""
    return db.execute(
        """SELECT * FROM calls WHERE report_id = ? AND kind = '신고'
        ORDER BY call_id""", [report_id],
    ).fetchone()


def night_policy(db: Connection) -> Policy:
    """승인을 묻는 길(ask)이 없다. 하거나, 거절하거나 둘뿐이다."""

    def label_rule(call: ToolCall, state: RunState) -> Decision:
        return Decision("allow", "분류는 아침에 고칠 수 있음")

    def call_rule(call: ToolCall, state: RunState) -> Decision:
        label = current_label(db, state.meta["report_id"])
        if label is None:
            return Decision("deny", "분류를 먼저 저장해야 함")
        if not must_call(label):
            return Decision("deny", "분류가 긴급이 아니라 부를 수 없음")
        return Decision("allow", "긴급이거나 확신이 없음")

    return Policy(VERSION, {
        "label_report": label_rule, "page_oncall": call_rule,
    })


def earlier_call(
    db: Connection, kind: str, service: str, at: str
) -> Row | None:
    """같은 종류, 같은 서비스로 한 시간 안에 당직자를 깨운 기록."""
    since = datetime.fromisoformat(at) - WITHIN
    return db.execute(
        """SELECT * FROM calls WHERE kind = ? AND service = ?
        AND joined_to IS NULL AND called_at BETWEEN ? AND ?
        ORDER BY call_id DESC LIMIT 1""",
        [kind, service, since.isoformat(), at],
    ).fetchone()


def looks_broken(db: Connection, service: str, at: str) -> bool:
    """오류율이 평소의 5배 이상이거나 점검이 멈췄는가."""
    row = db.execute(
        """SELECT usual_rate, event_id, error_rate FROM services
        LEFT JOIN service_events AS e ON e.service = services.service
        AND ? BETWEEN began_at AND ended_at
        WHERE services.service = ?""", [at, service],
    ).fetchone()
    if row["event_id"] is None:
        return False
    rate = row["error_rate"]
    return rate is None or rate >= row["usual_rate"] * WORSE


def got_worse(db: Connection, head: Row, report: Row) -> bool:
    """글이 같아도 그사이 서비스가 나빠졌는가. head는 앞서 분류한 신고."""
    label = current_label(db, head["report_id"])
    if label is None or call_of(db, head["report_id"]):
        return False  # 이미 사람이 봄
    before, now = (
        looks_broken(db, label["service"], one["received_at"])
        for one in (head, report)
    )
    return now and not before


def same_reports(
    reports: Sequence[Row], within: timedelta = timedelta(minutes=30)
) -> dict[str, str]:
    """글이 같은 신고를 앞의 신고에 묶는다. {뒤 번호: 앞 번호}

    reports는 접수한 시각 순서. 연락처와 띄어쓰기만 다른 글도 같게 본다.
    """
    first: dict[str, Row] = {}  # 글마다 묶음의 첫 신고
    joined: dict[str, str] = {}
    for report in reports:
        key = re.sub(r"\s", "", redact(report["body"]))
        at = datetime.fromisoformat(report["received_at"])
        head = first.get(key)
        if head is not None and at - datetime.fromisoformat(
            head["received_at"]
        ) <= within:
            joined[report["report_id"]] = head["report_id"]
        else:
            first[key] = report
    return joined
