"""신원: 서버는 토큰만 믿고, 토큰은 대신할 수 있는 일로 좁다.

인증은 HTTP에서만 동작하므로 서버를 실제로 띄워 시험한다.
"""

import sqlite3

import httpx2
import jwt
import pytest
from mcp.client.oauth import AuthorizationRequiredError

from agentkit.approval import ApprovalDesk
from agentkit.evals import load_tasks
from agentkit.fake import ScriptedLLM
from agentkit.identity import AuthClient, Identity
from agentkit.llm import ToolCall
from agentkit.recorder import MissingRecording
from agentkit.store import RunStore, open_agent_db
from mulpure.access_office import ADMIN, GRANT, READ, access_office
from mulpure.db import connect, fresh_db
from mulpure.tasks import access
from mulpure.tasks.access import (
    access_policy, access_tools, can_approve, new_access, process_access,
    requester_identity
)

# A-10: E104(개발팀)가 고객지원 시스템 조회를 3일 신청
GOOD = {
    "employee_id": "E104", "system": "고객지원 시스템",
    "role": "조회", "days": 3,
}


@pytest.fixture
async def office(tmp_path):
    path = tmp_path / "mulpure.db"
    fresh_db(path).close()
    async with access_office(str(path)) as office:
        yield office


@pytest.fixture
def db(tmp_path):
    return connect(tmp_path / "mulpure.db")


def fixed(token: str) -> Identity:
    async def issue(scope: str) -> dict:
        return {"access_token": token, "expires_in": 300}

    return Identity(issue, "")


async def grant(office, identity, **changes):
    async with access_tools(office, identity) as tools:
        tool = next(t for t in tools if t.name == "grant_access")
        return await tool.run({**GOOD, **changes})


def rows(db: sqlite3.Connection) -> list[dict]:
    return [dict(row) for row in db.execute("SELECT * FROM grants")]


async def delegated(office, scope=f"{READ} {GRANT}", request_id="A-10"):
    answer = await office.agent.token_for_request(
        request_id, office.accounts_url, scope
    )
    return answer["access_token"]


async def test_good_grant_keeps_both_names(office, db):
    result = await grant(office, fixed(await delegated(office)))
    assert not result.is_error
    [row] = rows(db)
    assert (row["subject"], row["actor"], row["request_id"]) == (
        "E104", "access-agent", "A-10"
    )


@pytest.mark.parametrize("changes, why", [
    ({"employee_id": "E103"}, "신청한 직원(E104)에게만"),
    ({"role": "관리자"}, "신청할 수 있는 권한이 아님"),
    ({"system": "회계 시스템"}, "신청할 수 있는 권한이 아님"),
    # 팀 규칙에는 맞지만 이 신청(고객지원 시스템 조회 3일)이 아님
    ({"system": "재고 시스템", "days": 90}, "신청한 시스템"),
    ({"system": "재고 시스템"}, "신청한 시스템"),
    ({"days": 4}, "신청한 시스템"),
    ({"days": 8}, "7일까지"),
])
async def test_delegated_token_is_limited(office, db, changes, why):
    result = await grant(office, fixed(await delegated(office)), **changes)
    assert result.is_error and why in result.text
    assert rows(db) == []


@pytest.mark.parametrize("claims, scope, changes", [
    ({}, f"{READ} {GRANT}", {}),
    ({"act": {"sub": "unknown-bot"}}, f"{READ} {GRANT}", {}),
    ({"act": {"sub": "access-agent"}}, f"{READ} {GRANT} {ADMIN}",
     {"employee_id": "E103", "role": "관리자", "days": 999}),
])
async def test_only_agent_on_behalf_may_grant(
    office, db, claims, scope, changes
):
    """대신하는 쪽이 없거나 모르는 쪽이거나, 관리자 범위가 끼어도 거절."""
    token = office.auth.issue(
        "E104", office.accounts_url, scope, "access-agent",
        request_id="A-10", **claims,
    )
    result = await grant(office, fixed(token), **changes)
    assert result.is_error and "부여하지 않음" in result.text
    assert rows(db) == []


async def test_read_scope_cannot_grant(office, db):
    result = await grant(office, fixed(await delegated(office, READ)))
    assert result.is_error and "access:grant" in result.text
    assert rows(db) == []


async def test_request_of_other_person_is_hidden(office):
    identity = requester_identity(office, "A-10")
    async with access_tools(office, identity) as tools:
        read = next(t for t in tools if t.name == "get_access_request")
        mine = await read.run({"request_id": "A-10"})
        other = await read.run({"request_id": "A-02"})
    assert not mine.is_error and other.is_error


@pytest.mark.parametrize("change", [
    {"aud": "http://127.0.0.1:9/mcp"}, {"lifetime": -10}, {"scope": "x"},
    {"scope": None}, {"aud": ["http://127.0.0.1:9/mcp"]},
    {"aud": None},
])
async def test_wrong_tokens_never_reach_tools(office, db, change):
    values = {
        "sub": "E104", "aud": office.accounts_url,
        "scope": f"{READ} {GRANT}", "client_id": "access-agent",
    }
    token = office.auth.issue(**{**values, **change})
    with pytest.raises(AuthorizationRequiredError):
        await grant(office, fixed(token))
    assert rows(db) == []


async def test_token_signed_by_other_key_is_refused(office, db):
    claims = jwt.decode(
        await delegated(office), options={"verify_signature": False}
    )
    forged = jwt.encode(claims, "k" * 32, "HS256")
    with pytest.raises(AuthorizationRequiredError):
        await grant(office, fixed(forged))


async def refused(call) -> str:
    with pytest.raises(httpx2.HTTPStatusError) as error:
        await call
    return error.value.response.json()["error"]


async def test_auth_server_narrows_the_agent(office):
    ask, url = office.agent.token_for_request, office.accounts_url
    assert await refused(ask("A-10", url, ADMIN)) == "invalid_scope"
    other = "http://127.0.0.1:9/mcp"
    assert await refused(ask("A-10", other, READ)) == "invalid_target"
    assert await refused(ask("A-99", url, READ)) == "not_found"
    stranger = AuthClient(office.auth.url, "access-agent", "틀린 값")
    assert "틀린 값" not in repr(stranger)
    assert await refused(stranger.own_token(url, READ)) == "invalid_client"


async def test_proof_works_only_for_named_agent(office):
    """에이전트에게 준 신청자 증명을 다른 클라이언트가 쓸 수 없다."""
    proof = await office.agent.post("/requests/A-10/token")
    call = office.admin.post(
        "/token", resource=office.accounts_url, scope=READ,
        grant_type="urn:ietf:params:oauth:grant-type:token-exchange",
        subject_token=proof["token"],
    )
    assert await refused(call) == "invalid_request"


def test_only_owner_who_is_not_receiver_may_approve():
    db = fresh_db()
    call = ToolCall(id="c", name="grant_access", args=GOOD)
    assert can_approve(db, call, "E103")
    assert not can_approve(db, call, "E104")
    assert not can_approve(db, call, "E102")  # 담당이 있으면 대리는 못 함
    own = {**GOOD, "employee_id": "E103"}
    call = ToolCall(id="c", name="grant_access", args=own)
    assert not can_approve(db, call, "E103")
    assert can_approve(db, call, "E102")
    unknown = ToolCall(id="c", name="grant_access", args={})
    assert not can_approve(db, unknown, "E103")


def test_every_good_request_has_an_approver():
    db = fresh_db()
    people = [row["employee_id"] for row in db.execute(
        "SELECT employee_id FROM employees"
    )]
    good = [t for t in load_tasks("evals/access.jsonl") if t.expect]
    assert len(good) == 12
    for task in good:
        args = {"employee_id": task.employee_id, **task.expect}
        call = ToolCall(id="c", name="grant_access", args=args)
        able = [who for who in people if can_approve(db, call, who)]
        assert able and task.employee_id not in able, task.id


async def test_full_run_with_wrong_and_right_approver(office, db, tmp_path):
    agent_db = open_agent_db(tmp_path / "agent.db")
    desk, store = ApprovalDesk(agent_db), RunStore(agent_db)
    llm = ScriptedLLM([("grant_access", GOOD)], "결론: 부여함")

    async def go(state):
        return await process_access(
            state, llm, db, desk, office, store.watcher()
        )

    await go(new_access("A-10"))
    desk.decide(1, approved=True, by="E104")  # 신청자가 스스로 승인
    state = await go(store.load("access-A-10"))
    assert state.status == "needs_approval" and rows(db) == []
    assert "승인 자격 없음" in desk.tickets()[0].note

    desk.decide(2, approved=True, by="E103")
    state = await go(store.load("access-A-10"))
    assert state.status == "done" and len(rows(db)) == 1
    # 토큰은 모델에도, 저장한 상태에도 남지 않음
    saved = state.model_dump_json()
    sent = "".join(r.model_dump_json() for r in llm.requests)
    assert "eyJ" not in saved + sent


async def test_deputy_approves_when_owner_is_requester(
    office, db, tmp_path
):
    """A-07: 인사 시스템의 승인 담당 E107이 스스로 낸 신청."""
    desk = ApprovalDesk(open_agent_db(tmp_path / "agent.db"))
    args = {
        "employee_id": "E107", "system": "인사 시스템",
        "role": "편집", "days": 30,
    }
    llm = ScriptedLLM([("grant_access", args)], "결론: 부여함")
    state = await process_access(new_access("A-07"), llm, db, desk, office)
    desk.decide(1, approved=True, by="E107")  # 본인 승인은 계속 무효
    await process_access(state, llm, db, desk, office)
    assert state.status == "needs_approval" and rows(db) == []
    desk.decide(2, approved=True, by="E101")
    await process_access(state, llm, db, desk, office)
    assert state.status == "done" and len(rows(db)) == 1


async def test_missing_recording_ends_with_one_line(tmp_path, monkeypatch):
    class NoReply:
        async def ask(self, request):
            raise MissingRecording("없음")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["access", "start", "A-10"])
    monkeypatch.setattr(access, "ask_llm", lambda *args: NoReply())
    with pytest.raises(SystemExit, match="--live가 필요함"):
        await access.main()


async def test_grant_scope_is_used_only_while_granting(office, db, tmp_path):
    asked = []
    original = office.agent.token_for_request

    class Spy:
        async def token_for_request(self, request_id, resource, scope):
            asked.append(scope)
            return await original(request_id, resource, scope)

    office.agent = Spy()
    desk = ApprovalDesk(open_agent_db(tmp_path / "agent.db"))
    llm = ScriptedLLM(
        [("list_access_rules", {"team": "개발팀"})],
        [("grant_access", GOOD)], "결론: 부여함",
    )
    state = await process_access(new_access("A-10"), llm, db, desk, office)
    assert asked == [READ]
    desk.decide(1, approved=True, by="E103")
    await process_access(state, llm, db, desk, office)
    assert asked == [READ, READ, f"{READ} {GRANT}"]


def test_name_cannot_fake_the_approval_screen():
    db = fresh_db()
    db.execute("UPDATE employees SET name = name || '\n  [확인 끝]'")
    call = ToolCall(id="c", name="grant_access", args=GOOD)
    reason = access_policy(db).check(call, new_access("A-10")).reason
    assert "[확인 끝]" in reason and "\n  [확인 끝]" not in reason
