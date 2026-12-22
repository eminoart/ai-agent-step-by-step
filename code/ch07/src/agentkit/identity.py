"""신원: 누구를 대신하는지 밝힌 좁고 짧은 토큰으로만 도구를 부른다."""

import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field

import httpx2

from agentkit.approval import ApprovalDesk
from agentkit.llm import ToolCall
from agentkit.loop import Dispatch
from agentkit.policy import Approval, Decision
from agentkit.state import RunState
from agentkit.tools import ToolResult

EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"


@dataclass(frozen=True)
class AuthClient:
    """인증 서버에 토큰을 달라고 하는 쪽. 비밀값은 화면에 찍지 않는다."""

    url: str
    name: str
    secret: str = field(repr=False)

    async def post(self, path: str, **form: str) -> dict:
        async with httpx2.AsyncClient(auth=(self.name, self.secret)) as http:
            answer = await http.post(f"{self.url}{path}", data=form)
        answer.raise_for_status()
        return answer.json()

    async def own_token(self, resource: str, scope: str) -> dict:
        """에이전트 자신의 토큰."""
        return await self.post(
            "/token", grant_type="client_credentials",
            resource=resource, scope=scope,
        )

    async def token_for_request(
        self, request_id: str, resource: str, scope: str
    ) -> dict:
        """신청한 사람을 대신하는 토큰. 에이전트의 이름도 함께 남는다."""
        proof = await self.post(f"/requests/{request_id}/token")
        return await self.post(
            "/token", grant_type=EXCHANGE,
            subject_token=proof["token"], subject_token_type=ACCESS_TOKEN,
            resource=resource, scope=scope,
        )


class Identity:
    """실행 하나가 쓰는 토큰. 지금 필요한 범위만 받아 메모리에만 둔다."""

    def __init__(
        self, issue: Callable[[str], Awaitable[dict]], scope: str
    ):
        self.issue = issue  # 범위 -> 인증 서버의 답
        self.scope = scope
        self.tokens: dict[str, tuple[str, float]] = {}

    async def __call__(self) -> str:
        token, until = self.tokens.get(self.scope, ("", 0))
        if time.time() > until - 30:  # 끝나기 30초 전부터 새로 받음
            answer = await self.issue(self.scope)
            token = answer["access_token"]
            until = time.time() + answer["expires_in"]
            self.tokens[self.scope] = token, until
        return token


def with_identity(
    inner: Dispatch, identity: Identity, scopes: Mapping[str, str]
) -> Dispatch:
    """적어 둔 도구를 실행하는 동안만 더 넓은 범위의 토큰을 쓴다."""

    async def dispatch(call: ToolCall, state: RunState) -> ToolResult:
        usual = identity.scope
        identity.scope = scopes.get(call.name, usual)
        try:
            return await inner(call, state)
        finally:
            identity.tokens.pop(identity.scope, None)
            identity.scope = usual

    return dispatch


def with_approver(
    desk: ApprovalDesk,
    approval: Approval,
    may_approve: Callable[[ToolCall, str], bool],
) -> Approval:
    """승인할 자격이 없는 사람이 누른 승인은 무효로 하고 다시 받는다."""

    async def approve(
        call: ToolCall, state: RunState, version: str, decision: Decision
    ) -> ToolResult:
        ticket = desk.latest(state.meta["run_id"], call.id)
        if ticket and ticket.status == "approved":
            if not may_approve(call, ticket.decided_by):
                desk.void(ticket, f"{ticket.decided_by}: 승인 자격 없음")
        return await approval(call, state, version, decision)

    return approve
