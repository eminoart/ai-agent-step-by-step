"""세 언어로 옮긴 지문과 키가 파이썬과 같은 값을 내는지 본다."""

import sqlite3
from datetime import UTC, datetime

import make_vectors
import pytest
from compare import (
    CASES, computed, expected, our_text, portable, rfc_text, sha256,
)
from langs import ROOT, VECTORS

from agentkit.approval import ApprovalDesk
from agentkit.llm import ToolCall

# 옮기면 달라지는 것으로 확인한 것. SDK나 언어를 올리면 다시 본다
DIFFERENT = {
    "typescript": {"금액이 38000.0으로 옴", "지수 1e16",
                   "작은 소수 0.0000001", "음수 영 -0.0",
                   "2의 53제곱보다 큰 정수"},
    "java": {"지수 1e16", "작은 소수 0.0000001"},
    "csharp": {"금액이 38000.0으로 옴", "지수 1e16",
               "작은 소수 0.0000001", "음수 영 -0.0", "같은 키가 두 번"},
}


@pytest.mark.parametrize("lang", VECTORS)
def test_same_values(lang):
    if not VECTORS[lang][1].exists():
        pytest.skip("만들지 않음")
    want, got = expected(), computed(lang)
    assert got.keys() == want.keys()
    wrong = {n for n in want if got[n]["value"] != want[n]}
    assert not wrong & portable()  # 옮겨도 되는 것은 모두 같다
    assert wrong == DIFFERENT[lang]


def test_file_is_what_python_makes(tmp_path, monkeypatch):
    monkeypatch.setattr(make_vectors, "OUT", tmp_path / "v.json")
    make_vectors.main()
    assert (tmp_path / "v.json").read_text("utf-8") == (
        ROOT / "vectors.json").read_text("utf-8")


def test_order_changes_nothing_but_content_does():
    value = {c["name"]: c["sha256"] for c in CASES["fingerprint"]}
    same = {"기본", "키 순서만 바꿈", "원문의 띄어쓰기만 바꿈",
            "한글을 이스케이프로 보냄"}
    assert len({value[n] for n in same}) == 1
    others = [v for n, v in value.items() if n not in same]
    assert len({value["기본"], *others}) == len(others) + 1


def test_our_text_is_what_the_fingerprint_hashes():
    for case in CASES["fingerprint"]:
        assert sha256(our_text(case)) == case["sha256"]


def test_fingerprint_is_not_rfc_8785():
    for case in CASES["fingerprint"]:
        text = rfc_text(case)
        assert text is None or sha256(text) != case["sha256"]


def test_key_is_the_same_shape_as_chapter_8():
    source = (ROOT.parents[1] / "ch08/src/mulpure/tasks/purchase.py")
    assert ("""return f"{state.meta['request_id']}/{call.args.get('sku')}\""""
            in source.read_text("utf-8"))


@pytest.mark.parametrize("ends, usable", [
    ("2026-12-22T19:00:00+09:00", False),  # 세계 표준시 10시. 이미 지남
    ("2026-12-22T19:30:00+09:00", False),  # 정확히 지금
    ("2026-12-22T20:00:00+09:00", True),
    ("2026-12-22T11:00:00Z", True),  # 자바 Instant가 적는 모양
])
def test_expiry_is_compared_as_time(tmp_path, ends, usable):
    """다른 언어가 자기 시간대로 적은 기한도 같은 순간으로 본다."""
    now = datetime(2026, 12, 22, 10, 30, tzinfo=UTC)
    db = sqlite3.connect(tmp_path / "agent.db")
    desk = ApprovalDesk(db, now=lambda: now)
    call = ToolCall(id="c1", name="refund", args={})
    number = desk.ask(call, "refund-R-01", "2026-12-01", "까닭")
    db.execute("UPDATE approvals SET expires_at = ?", [ends])
    assert desk.decide(number, True, "E101") is usable


@pytest.mark.skipif(not VECTORS["typescript"][1].exists(),
                    reason="만들지 않음")
def test_typescript_refuses_numbers_it_cannot_hold():
    """다른 번호 둘이 같은 지문을 갖지 않게, 틀릴 수 있으면 멈춘다."""
    got = computed("typescript")
    refused = {c["name"] for c in CASES["fingerprint"]
               if got[c["name"]]["rfc"] is None}
    assert refused == {"지수 1e16", "2의 53제곱보다 큰 정수"}
    for case in CASES["fingerprint"]:
        if case["name"] not in refused:
            assert got[case["name"]]["rfc"] == sha256(rfc_text(case))
