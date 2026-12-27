"""위임 기준표를 읽는 코드와, 앞 장 업무까지 함께 지키는지 본다."""

import json
import tomllib
from pathlib import Path

import pytest

from agentkit.approval import ApprovalDesk, approval_by
from agentkit.delegation import (
    Auto, Job, ShadowLog, load_jobs, with_delegation, with_table
)
from agentkit.fake import ScriptedLLM
from agentkit.llm import ToolCall
from agentkit.loop import make_dispatch, run_agent
from agentkit.policy import Decision, Policy
from agentkit.state import RunState
from agentkit.store import open_agent_db
from agentkit.tools import tool
from mulpure.check_table import all_tools, compare
from mulpure.db import fresh_db
from mulpure.tasks.refunds import (
    new_refund, refund_dispatch, refund_tools
)

ROW = dict(
    id="x", name="시험", scope="스스로 실행", if_wrong="-", undo="-",
    sent_out="-", guards=["-"], evidence="-",
    tools={"look": "조회", "write": "자동"}, limits={"minutes": 1},
    auto=Auto(stage="일부", only=["3층"]),
)


def job(**changes) -> Job:
    return Job(**{**ROW, **changes})


def test_every_job_is_filled_in():
    text = Path("delegation.toml").read_text(encoding="utf-8")
    jobs = tomllib.loads(text)["job"]
    assert len(jobs) == 12
    assert list(load_jobs()) == [row["id"] for row in jobs]
    assert jobs[-1]["id"] == "rooms"


def test_table_matches_every_tool_in_the_code():
    jobs, found = load_jobs(), all_tools()
    assert compare(jobs, found) == []
    found["stock"]["drop_stock"] = "write"  # 표에 적지 않고 더한 도구
    del jobs["refunds"].tools["refund"]
    jobs["mails"].tools["save_reply"] = "조회"
    assert len(compare(jobs, found)) == 3


@pytest.mark.parametrize("changes, words", [
    ({"undo": ""}, "undo 칸이 비어"),
    ({"scope": "알아서"}, "가운데 하나로 시작"),
    ({"scope": "조회"}, "도구에 자동"),
    ({"scope": "승인받고 실행"}, "도구에 자동"),
    ({"auto": None}, "[job.auto]도"),
    ({"limits": {}}, "[job.limits]"),
    ({"auto": Auto(stage="일부")}, "only에"),
    ({}, ""),
    ({"tools": {"write": "승인"}, "scope": "승인받고 실행"}, ""),
])
def test_contradictions_are_found(changes, words):
    problems = " ".join(job(**changes).problems())
    assert words in problems and bool(words) == bool(problems)


def test_one_bad_row_stops_everything(tmp_path):
    blank = Path("my-job.toml")
    with pytest.raises(ValueError):  # 빈 양식은 그대로 쓸 수 없음
        load_jobs(blank)
    good = Path("delegation.toml").read_text(encoding="utf-8")
    path = tmp_path / "table.toml"
    path.write_text(
        good.replace('stage = "일부"', 'stage = "아마"'), encoding="utf-8"
    )
    with pytest.raises(ValueError):
        load_jobs(path)
    path.write_text(good.replace("undo_minutes", "typo = 1\nundo_minutes")
                    .replace("[job.auto]", "[job.otto]"), encoding="utf-8")
    with pytest.raises(ValueError):
        load_jobs(path)


ALLOW, ASK, DENY = (Decision(k, "까닭") for k in ("allow", "ask", "deny"))


@pytest.mark.parametrize("level, stage, part, rule, kind", [
    ("자동", "전체", "1층", ALLOW, "allow"),
    ("자동", "일부", "3층", ALLOW, "allow"),
    ("자동", "일부", "1층", ALLOW, "ask"),
    ("자동", "그림자", "3층", ALLOW, "ask"),
    ("자동", "전체", "3층", ASK, "ask"),
    ("자동", "전체", "3층", DENY, "deny"),
    ("승인", "전체", "3층", ALLOW, "ask"),
    ("승인", "전체", "3층", DENY, "deny"),
    ("초안", "전체", "3층", ALLOW, "allow"),
])
def test_the_stricter_side_wins(level, stage, part, rule, kind):
    one = job(tools={"write": level}, auto=Auto(stage=stage, only=["3층"]))
    assert one.decide("write", rule, part).kind == kind


def test_unlisted_tool_is_denied():
    assert job().decide("other", ALLOW, "3층").kind == "deny"


async def test_shadow_writes_down_and_changes_nothing():
    done = []

    @tool(effect="write")
    def write(value: int) -> str:
        """바꾼다."""
        done.append(value)
        return "바꿈"

    def rule(call, state):
        kinds = {1: "allow", 2: "ask", 3: "deny"}
        return Decision(kinds[call.args["value"]], "까닭")

    agent_db = open_agent_db(":memory:")
    desk, log = ApprovalDesk(agent_db), ShadowLog(agent_db)
    inner = make_dispatch([write])
    dispatch = with_delegation(
        inner, [write], job(auto=Auto(stage="그림자")),
        Policy("1", {"write": rule}), approval_by(desk, inner),
        lambda call, state: "3층", log,
    )
    state = RunState.start("", "", run_id="r")
    results = [
        await dispatch(
            ToolCall(id=str(n), name="write", args={"value": n}), state
        ) for n in (1, 2, 3)
    ]
    assert done == [] and desk.tickets() == []
    assert [row["would"] for row in log.rows()] == ["스스로 실행", "승인 요청"]
    assert [one.is_error for one in results] == [False, False, True]


def test_table_and_code_must_agree_on_reading():
    @tool(effect="write")
    def look() -> str:
        """읽는 척하지만 바꾼다."""
        return ""

    with pytest.raises(ValueError, match="write인데 표는 조회"):
        with_table(make_dispatch([look]), [look], job())


async def test_code_alone_cannot_add_a_tool():
    done = []

    @tool(effect="write")
    def erase() -> str:
        """지운다."""
        done.append(1)
        return ""

    inner = make_dispatch([erase])
    dispatch, state = with_table(inner, [erase], job()), RunState.start("", "")
    result = await dispatch(ToolCall(id="1", name="erase", args={}), state)
    assert "위임 기준표에 없어" in result.text and done == []
    unknown = ToolCall(id="2", name="eraze", args={})
    assert await dispatch(unknown, state) == await inner(unknown, state)


# 앞 장의 환불을 표로 한 번 더 감싸도 하는 일과 요청이 같은지
REFUND = ("refund", {"request_id": "R-02", "quantity": 4,
                     "reason": "변심", "amount": 30000})
SCRIPT = [
    [("get_refund_request", {"request_id": "R-02"})],
    [("get_purchase", {"order_no": "MO-24102"})], [REFUND], "끝",
]


async def refund_run(wrapped: bool):
    db, desk = fresh_db(), ApprovalDesk(open_agent_db(":memory:"))
    tools, dispatch = refund_tools(db), refund_dispatch(db, desk)
    if wrapped:
        dispatch = with_table(dispatch, tools, load_jobs()["refunds"])
    llm = ScriptedLLM(*SCRIPT)
    state = await run_agent(new_refund("R-02"), llm, tools, dispatch)
    sent = [request.model_dump_json() for request in llm.requests]
    paper = [(t.args, t.reason, t.fingerprint) for t in desk.tickets()]
    return state.model_dump(), sent, paper


async def test_table_does_not_change_an_earlier_job():
    before, after = await refund_run(False), await refund_run(True)
    assert json.dumps(before, ensure_ascii=False) == json.dumps(
        after, ensure_ascii=False
    )
    assert before[0]["status"] == "needs_approval"
