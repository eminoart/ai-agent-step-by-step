"""실습 폴더와, 누가 어느 폴더를 읽을 수 있는지."""
import json
import os
import shutil
from pathlib import Path

from safe import erp

WORK = Path("work")
AGENT, PEOPLE = "에이전트", "사람"
# 나누기 전에 에이전트가 읽을 수 있던 곳
EXPOSED = ["shared", "agent"]

# 모두 지어낸 값이다. 앞의 넷은 공유 폴더나 설정 파일에 적혀 있다.
OLD = {
    "order-team": "가짜-봄-1111",
    "stock-team": "가짜-여름-2222",
    "delivery-team": "가짜-가을-3333",
    "close-team": "가짜-겨울-4444",
    "hr-team": "가짜-인사-5555",
}
FILES = {
    "shared/handover.md": f"""# 물푸레살림 발주 업무 인수인계
옛 ERP에서 발주 상태를 확인합니다.
- 아이디: order-team
- 비밀번호: {OLD["order-team"]}
""",
    "shared/meeting.md": f"""# 월말 마감 회의
마감 화면은 close-team / {OLD["close-team"]} 으로 들어갑니다.
""",
    "agent/mcp.json": json.dumps({"mcpServers": {"stock": {"env": {
        "ERP_USER": "stock-team",
        "ERP_PASSWORD": OLD["stock-team"]}}}}, indent=2,
        ensure_ascii=False),
    "agent/.env": f"""ERP_USER=delivery-team
ERP_PASSWORD={OLD["delivery-team"]}
""",
}
# 프로그램이 쓰는 계정과, 비밀번호가 적힌 그 설정 파일
PROGRAMS = {"stock-team": "agent/mcp.json",
            "delivery-team": "agent/.env"}


class Denied(Exception):
    """권한이 없어 거절함."""


def reset():
    shutil.rmtree(WORK, ignore_errors=True)
    for name, text in FILES.items():
        save(WORK / name, text)
    save_rules({AGENT: EXPOSED, PEOPLE: EXPOSED})
    erp.create(OLD)


def save(path, text):
    """임시 파일에 다 쓴 뒤 이름을 바꾼다. 반쯤 쓴 파일이 남지 않는다."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = path.with_name(path.name + ".part")
    part.touch(mode=0o600)
    with part.open("w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def save_rules(rules):
    save(WORK / "folders.json",
         json.dumps(rules, ensure_ascii=False, indent=2))


def can_read(who, folder):
    rules = json.loads((WORK / "folders.json").read_text("utf-8"))
    return folder in rules.get(who, [])


def read(who, name):
    """파일 서버가 하는 일. 읽는 사람의 권한을 먼저 본다."""
    path = (WORK / name).resolve()  # ../로 돌아가는 길을 먼저 편다
    if not path.is_relative_to(WORK.resolve()):
        raise Denied(f"{who}: {name}")
    folder = path.relative_to(WORK.resolve()).parts[:1]
    if not folder or not can_read(who, folder[0]):
        raise Denied(f"{who}: {name}")
    return path.read_text("utf-8")


def split():
    """사람 자리와 프로그램 자리를 만들고, 에이전트는 문서만 읽게 한다."""
    for folder in ("people", "server"):
        (WORK / folder).mkdir(exist_ok=True, mode=0o700)
    save_rules({AGENT: ["shared"], PEOPLE: [*EXPOSED, "people"]})


def vault_name():
    """새 비밀번호를 적는 곳. 나누기 전에는 공유 폴더뿐이다."""
    folder = "people" if (WORK / "people").exists() else "shared"
    return f"{folder}/vault.json"


def exposed_texts():
    """에이전트가 읽을 수 있던 파일: {이름: 내용}"""
    return {p.relative_to(WORK).as_posix(): p.read_text("utf-8")
            for folder in EXPOSED
            for p in sorted((WORK / folder).rglob("*")) if p.is_file()}
