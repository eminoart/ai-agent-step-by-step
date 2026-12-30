"""앞 실습의 완성 상태: 토큰과 범위만 확인하는 계정 서버."""

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError

from mulpure.servers.token_check import TokenCheck, auth_settings


def accounts_server(
    db_path: str, url: str, issuer: str, check_audience: bool = True
) -> MCPServer:
    mcp = MCPServer(
        "mulpure-accounts", log_level="CRITICAL",
        token_verifier=TokenCheck(issuer, url, check_audience),
        auth=auth_settings(issuer, url, "access:read"),
    )

    @mcp.tool()
    def grant_access(employee_id: str, system: str, role: str) -> str:
        """직원에게 시스템 권한을 준다."""
        token = get_access_token()
        if "access:grant" not in token.scopes:
            raise ToolError(
                "이 토큰에는 권한을 부여할 범위(access:grant)가 없음"
            )
        # 아직 실제로 바꾸지 않음. 누구인지는 뒤 실습에서 봄
        return f"통과(토큰의 주체: {token.subject})"

    return mcp
