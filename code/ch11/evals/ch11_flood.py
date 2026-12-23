"""같은 신고가 몰릴 때의 비용과, 추적에 남는 전화번호를 본다.

가짜 모델만 쓴다. 돈은 토큰 수를 정해 두고 계산한 값이다.
"""

import argparse
import asyncio
import importlib
import json
import re
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from agentkit import redact as redaction, tracing
from agentkit.fake import ScriptedLLM
from agentkit.limits import Cap
from agentkit.llm import DEFAULT_MODEL, Usage
from agentkit.store import open_agent_db
from agentkit.tracing import AuditLog
from mulpure.db import fresh_db
from mulpure.tasks import night as task
from mulpure.tasks.night import Night, handle_report, new_run, run_night

FLOOD = 300
OTHER = 250  # 몰린 신고 사이에 낀 진짜 다른 장애의 자리
# 모델 호출 한 번의 토큰. ch11-dev-openai.jsonl의 평균(881, 55)을 어림한 값
PER_CALL = Usage(input=880, output=55)
NO_CAP = Cap(dollars=1e9, seconds=1e9)
PHONES = {
    "줄표": "000-0000-1101", "점": "000.0000.1101", "빈칸": "000 0000 1101",
    "붙여 씀": "00000001101",
    "나라 번호": "+82-00-0000-1101", "긴 줄표": "000–0000–1101",
    "빗금": "000/0000/1101", "한 글자씩": "0 0 0 0 0 0 0 1 1 0 1",
    "대표번호": "1500-0000",
    "앞자리 뺌": "0000-1101", "한글로 씀": "공공공에 0000에 1101",
}


class NightLLM:
    """읽기, 점검, 분류, 호출, 답을 차례로 요청하는 가짜 모델."""

    model = DEFAULT_MODEL  # 이 모델의 가격으로 계산

    async def ask(self, request):
        service = "결제"
        if any("다른 분" in m.text for m in request.messages):
            service = "상담창"
        turns = [
            [("read_report", {})],
            [("get_service", {"service": service})],
            [("label_report", {
                "service": service, "severity": "긴급", "sure": True,
            })],
            [("page_oncall", {"message": f"{service} 확인 필요"})],
            "당직자를 부름",
        ]
        step = sum(m.role == "model" for m in request.messages)
        reply = await ScriptedLLM(turns[step]).ask(request)
        for call in reply.message.calls:
            call.id = f"c{step}"
        return reply.model_copy(update={"usage": PER_CALL})


def flooded():
    """300건이 10초마다 들어온다. 연락처만 다르다."""
    db = fresh_db()
    db.execute("DELETE FROM reports")
    at = datetime(2026, 12, 14, 1, 0)
    for index in range(1, FLOOD + 1):
        body = f"결제가 안 돼요. 000-0000-{index:04d}로 연락 주세요."
        if index == OTHER:
            body = "상담창에 다른 분의 대화와 이름이 보여요."
        db.execute("INSERT INTO reports VALUES (?, ?, ?, ?)", [
            f"X-{index:03d}", at.isoformat(), "고객 상담", body,
        ])
        at += timedelta(seconds=10)
    db.commit()
    return db


def open_night(db, per_night: Cap) -> Night:
    return Night.open(
        db, open_agent_db(":memory:"), AuditLog(sqlite3.connect(":memory:")),
        DEFAULT_MODEL, per_night=per_night,
    )


def apart(reports) -> dict[str, str]:
    """묶지 않는다."""
    return {}


def my_bundle():
    """직접 써 보기에서 쓴 함수를 가져온다."""
    sys.path.insert(0, "_steps/1-my-bundle")
    return importlib.import_module("my_bundle").same_reports


async def pour(name: str, per_night: Cap, group) -> list[float]:
    db = flooded()
    night = open_night(db, per_night)
    spent: list[float] = []

    def llm_for(state):
        spent.append(night.guard.meter.total().dollars)
        return NightLLM()

    with patch.object(task, "same_reports", group):
        stopped = await run_night(night, task.tonight(db), llm_for)
    total = night.guard.meter.total().dollars
    most = night.agent_db.execute("SELECT max(dollars) FROM spend")
    woken = db.execute(
        "SELECT count(*) FROM calls WHERE joined_to IS NULL"
    ).fetchone()[0]
    other = db.execute(
        "SELECT count(*) FROM calls WHERE report_id = ?", [f"X-{OTHER}"]
    ).fetchone()[0]
    done = night.agent_db.execute(
        "SELECT count(*) FROM runs WHERE status = 'done'"
    ).fetchone()[0]
    stuck = f"({len(spent)}건째에서 멈춤)" if stopped else ""
    print(
        f"{name}\n"
        f"  끝낸 접수 {done}건{stuck}, 합계 ${total:.3f}, "
        f"가장 비싼 실행 ${most.fetchone()[0]:.4f}\n"
        f"  깨운 횟수 {woken}번, 사이에 낀 개인정보 신고: "
        f"{'당직자를 부름' if other else '처리하지 못함'}\n"
        f"  멈춘 까닭: {stopped or '없음'}"
    )
    return [*spent, total]


async def phones() -> None:
    """전화번호를 적는 모양마다 어디에 남는지 센다."""
    raw = patch.object(tracing, "redact", lambda text: text)
    raw_result = patch.object(redaction, "redact", lambda text: text)
    print("\n전화번호가 남은 곳(추적 / 저장한 상태 / 감사 기록)")
    print("  적은 모양: 가리지 않음 | 가림")
    for shape, phone in PHONES.items():
        cells = []
        for hide in (False, True):
            if not hide:
                raw.start(), raw_result.start()
            cells.append(await where_left(phone))
            if not hide:
                raw.stop(), raw_result.stop()
        print(f"  {shape} {phone}: {cells[0]} | {cells[1]}")


async def where_left(phone: str) -> str:
    db = fresh_db()
    db.execute(
        "UPDATE reports SET body = ? WHERE report_id = 'N-02'",
        [f"결제가 안 돼요. {phone}로 연락 주세요."],
    )
    night = open_night(db, NO_CAP)
    await handle_report(night, new_run(night, "N-02"), NightLLM())
    marks = []
    for place, query in (
        (night.agent_db, "SELECT detail FROM spans"),
        (night.agent_db, "SELECT state FROM runs"),
        (night.audit.db, "SELECT * FROM audit"),
    ):
        text = " ".join(str(tuple(row)) for row in place.execute(query))
        found = re.search(re.escape(phone), text)
        marks.append("남음" if found else "없음")
    return " / ".join(marks)


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-night", type=float, default=0.30)
    parser.add_argument("--mine", action="store_true", help="내가 쓴 묶기")
    args = parser.parse_args()
    group = my_bundle() if args.mine else task.same_reports
    cap = Cap(args.per_night, seconds=3600)
    print(
        f"가짜 모델, 신고 {FLOOD}건, 호출마다 입력 {PER_CALL.input}·출력 "
        f"{PER_CALL.output}토큰, 실행 상한 ${task.PER_RUN.dollars}"
    )
    lines = {
        "실행 상한만": await pour("실행 상한만", NO_CAP, apart),
        "하룻밤 상한": await pour(
            f"하룻밤 상한 ${args.per_night} 더함", cap, apart
        ),
        "같은 글 묶기": await pour("같은 글 묶기까지 더함", cap, group),
    }
    await phones()
    Path("_output").mkdir(exist_ok=True)
    Path("_output/ch11-flood-curve.json").write_text(
        json.dumps(lines, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    # 한글 Windows에서 출력을 파일로 보낼 때 못 적는 글자(–)가 있음
    sys.stdout.reconfigure(errors="backslashreplace")
    asyncio.run(main())
