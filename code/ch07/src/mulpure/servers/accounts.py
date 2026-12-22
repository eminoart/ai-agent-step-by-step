"""계정 권한 MCP 서버. 토큰을 보고 누구를 위해 무엇을 할지 정한다."""

from contextlib import closing
from datetime import timedelta
from typing import Annotated, Literal

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

import mulpure
from mulpure.db import connect
from mulpure.servers.token_check import TokenCheck, auth_settings

AGENT = "access-agent"  # 신청자를 대신해도 되는 쪽
RequestId = Annotated[str, Field(description="신청 번호. 예: A-01")]
EmployeeId = Annotated[str, Field(description="권한을 받을 직원의 사번")]
Role = Literal["조회", "편집", "관리자"]
Days = Annotated[int, Field(description="권한을 줄 날 수", gt=0)]


def refusal(
    token: AccessToken, employee_id: str, rule: dict | None, days: int,
    asked_days: int, compare_tokens: bool = False,
) -> str:
    """부여하면 안 되는 까닭. 괜찮으면 빈 글."""
    on_behalf = (token.claims or {}).get("act", {}).get("sub") == AGENT
    if not on_behalf and not compare_tokens:
        return "신청자를 대신하는 토큰이 아님"
    if not on_behalf and "access:admin" in token.scopes:
        return ""  # 비교 실험에서만. 관리자 토큰은 묻지 않고 통과
    if "access:grant" not in token.scopes:
        return "이 토큰에는 권한을 부여할 범위(access:grant)가 없음"
    if on_behalf and employee_id != token.subject:
        return f"신청한 직원({token.subject})에게만 부여할 수 있음"
    if rule is None:
        return "이 직원의 팀이 신청할 수 있는 권한이 아님"
    if days > rule["max_days"]:
        return f"기간은 {rule['max_days']}일까지"
    if on_behalf and days > asked_days:
        return "신청한 시스템, 권한, 기간을 넘음"
    return ""


def accounts_server(
    db_path: str, url: str, issuer: str, compare_tokens: bool = False
) -> MCPServer:
    """compare_tokens는 비교 실험용. 실무 코드로 옮기지 않는다."""
    mcp = MCPServer(
        "mulpure-accounts", log_level="ERROR",
        token_verifier=TokenCheck(issuer, url),
        auth=auth_settings(issuer, url, scope="access:read"),
    )

    def query(sql: str, *values) -> list[dict]:
        with closing(connect(db_path)) as db, db:
            return [dict(row) for row in db.execute(sql, values)]

    @mcp.tool()
    def get_access_request(request_id: RequestId) -> dict:
        """권한 신청을 낸 직원, 소속 팀, 신청 글을 본다."""
        rows = query(
            """SELECT request_id, employee_id, team, message
            FROM access_requests JOIN employees USING (employee_id)
            WHERE request_id = ?""",
            request_id,
        )
        token = get_access_token()
        mine = token.claims.get("request_id", request_id)
        if not rows or mine != request_id:
            raise ToolError(f"볼 수 있는 신청이 아님: {request_id}")
        return rows[0]

    @mcp.tool()
    def list_access_rules(team: str) -> dict:
        """팀이 신청할 수 있는 시스템, 권한, 최대 기간(일)을 본다."""
        rows = query(
            """SELECT system, role, max_days FROM access_rules
            WHERE team = ?""",
            team,
        )
        return {"rules": rows}

    @mcp.tool()
    def grant_access(
        employee_id: EmployeeId, system: str, role: Role, days: Days
    ) -> dict:
        """직원에게 시스템 권한을 정한 기간 동안 준다."""
        token = get_access_token()
        rules = query(
            """SELECT max_days FROM access_rules
            JOIN employees USING (team)
            WHERE employee_id = ? AND system = ? AND role = ?""",
            employee_id, system, role,
        )
        # 토큰에 적힌 신청에서 같은 시스템과 권한을 고른 날 수. 없으면 0
        asked = query(
            """SELECT days FROM access_requests
            WHERE request_id = ? AND system = ? AND role = ?""",
            token.claims.get("request_id"), system, role,
        )
        why = refusal(
            token, employee_id, rules[0] if rules else None, days,
            asked[0]["days"] if asked else 0, compare_tokens,
        )
        if why:
            raise ToolError(f"부여하지 않음: {why}")
        act = token.claims.get("act", {})
        return query(
            """INSERT INTO grants
            (employee_id, system, role, until, subject, actor, request_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            RETURNING grant_id, employee_id, system, role, until""",
            employee_id, system, role,
            str(mulpure.TODAY + timedelta(days=days)),
            # 누구였는지는 모델이 보낸 인자가 아니라 토큰에서 읽음
            token.subject, act.get("sub", token.client_id),
            token.claims.get("request_id", ""),
        )[0]

    return mcp
