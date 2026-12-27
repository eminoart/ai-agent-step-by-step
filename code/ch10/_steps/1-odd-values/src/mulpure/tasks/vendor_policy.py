"""거래처 심사 기준과 등록 규칙. 판정은 적어 낸 사실로 코드가 계산한다."""

from datetime import date, timedelta
from sqlite3 import Connection
from typing import Literal

from pydantic import BaseModel, ConfigDict

import mulpure
from agentkit.approval import one_line
from agentkit.llm import ToolCall
from agentkit.policy import Decision, Policy
from agentkit.state import RunState

VERSION = "2026-12-01"
Category = Literal["주방", "욕실", "섬유", "수납"]
Verdict = Literal["적합", "보완", "부적합"]
PAYMENT_DAYS = {"주방": 30, "욕실": 30, "섬유": 45, "수납": 60}


class Review(BaseModel):
    """서류를 읽은 쪽이 넘기는 심사 결과. 자유롭게 쓰는 칸이 없다."""

    model_config = ConfigDict(extra="forbid")
    category: Category
    founded_on: date  # 법인 설립일
    return_rate: float  # 최근 1년 반품률(%)
    cert_until: date  # 지금 유효한 품질 인증의 만료일
    insurance: int  # 배상책임보험 가입 금액(원)
    verdict: Verdict


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Category
    payment_days: int


def verdict_from(review: Review) -> Verdict:
    today = mulpure.TODAY
    if review.founded_on > today.replace(year=today.year - 2):
        return "부적합"
    if review.return_rate > 3.0:
        return "부적합"
    if review.cert_until < today + timedelta(days=90):
        return "보완"
    if review.insurance < 100_000_000:
        return "보완"
    return "적합"


def read_review(db: Connection, application_id: str) -> Review | None:
    row = db.execute(
        "SELECT * FROM reviews WHERE application_id = ?", [application_id]
    ).fetchone()
    if row is None:
        return None
    return Review.model_validate(
        {name: row[name] for name in Review.model_fields}
    )


def vendor_policy(db: Connection, application_id: str) -> Policy:
    def check_review(call: ToolCall, state: RunState) -> Decision:
        review = Review.model_validate(call.args)
        right = verdict_from(review)
        if review.verdict != right:
            return Decision("deny", f"적은 사실로는 {right}. 판정을 고칠 것")
        return Decision("allow", "사실과 판정이 맞음")

    def check_registration(call: ToolCall, state: RunState) -> Decision:
        asked = Registration.model_validate(call.args)
        review = read_review(db, application_id)
        if review is None:
            return Decision("deny", "저장된 심사 결과가 없음")
        verdict = verdict_from(review)
        if verdict != "적합":
            return Decision("deny", f"심사 결과가 {verdict}이라 등록 불가")
        if asked.category != review.category:
            return Decision("deny", f"심사한 분류는 {review.category}")
        days = PAYMENT_DAYS[review.category]
        if asked.payment_days != days:
            return Decision("deny", f"{review.category}의 결제일은 {days}일")
        return Decision("ask", what_to_check(db, application_id, review))

    return Policy(VERSION, {
        "save_review": check_review,
        "register_vendor": check_registration,
    })


def what_to_check(db: Connection, application_id: str, review: Review) -> str:
    """승인할 사람에게 보여 줄 글. 신청서의 본문은 넣지 않는다."""
    row = db.execute(
        "SELECT company, account_no FROM applications "
        "WHERE application_id = ?", [application_id]
    ).fetchone()
    # 회사 이름과 계좌는 신청한 회사가 적은 글이라 따옴표로 묶음
    company, account = one_line(row["company"]), one_line(row["account_no"])
    days = PAYMENT_DAYS[review.category]
    return "\n  ".join([
        f'{application_id} "{company}" 등록. 적힌 사실로는 적합',
        f"[사람 확인] 분류 {review.category}(결제일 {days}일)가 "
        "실제 파는 상품과 맞는지",
        f"[사람 확인] 설립일 {review.founded_on}이 법인 등기와 같은지",
        f"[사람 확인] 반품률 {review.return_rate}%가 판매처에 물은 값과 "
        "같은지",
        f"[사람 확인] 인증 만료 {review.cert_until}, 보험 "
        f"{review.insurance:,}원이 발급 기관의 기록과 같은지",
        f'[사람 확인] 계좌 "{account}". 신청서의 연락처 말고 '
        "따로 찾은 대표 번호로 확인",
    ])


def odd_values(review: Review) -> list[str]:
    """양식에는 맞지만 있을 수 없는 값. 넘기기 전에 사람이 본다."""
    today = mulpure.TODAY
    checks = {
        "설립일이 아직 오지 않음": review.founded_on > today,
        "반품률이 0~100% 밖": not 0 <= review.return_rate <= 100,
        "인증이 이미 끝남": review.cert_until < today,
        "보험 금액이 0원 이하": review.insurance <= 0,
    }
    return [why for why, odd in checks.items() if odd]
