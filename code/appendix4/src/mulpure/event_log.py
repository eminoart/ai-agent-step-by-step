"""시스템 기록 5만 행을 만든다. 씨앗값이 같으면 늘 같은 기록이다."""

import hashlib
import os
import random
import sqlite3
from datetime import datetime, timedelta
from math import cos, pi
from pathlib import Path

import mulpure

SEED = 20261214
ROWS = 50_000  # 평소 기록. 아래의 사고와 로그인 시도가 더해진다
BEGIN = datetime(2026, 12, 7)
STORES = [
    "가람점", "나루점", "다온점", "라온점", "마루점", "바름점",
    "사랑점", "아름점", "자람점", "차오름점", "하늘점", "한빛점",
]
KINDS = ["결제", "재고 조회", "주문 조회", "로그인"]
CODES = {
    "결제": ["P51", "P14", "P91"], "재고 조회": ["S20", "S31"],
    "주문 조회": ["O70", "O44"], "로그인": ["L01"],
}
# 매장, 시작, 이어진 분, 종류, 오류 코드, 건수
INCIDENTS = [
    # 앞의 둘은 도구를 고칠 때만 쓰는 개발용 과제의 자료
    ("나루점", "12-07 14:20", 60, "결제", "P91", 130),
    ("자람점", "12-08 19:30", 40, "재고 조회", "S31", 42),
    ("가람점", "12-09 15:10", 50, "주문 조회", "O70", 95),
    ("하늘점", "12-10 12:20", 30, "결제", "P14", 34),
    ("마루점", "12-11 17:50", 120, "결제", "P91", 410),
    ("다온점", "12-12 10:30", 80, "재고 조회", "S20", 230),
    ("아름점", "12-12 20:40", 60, "주문 조회", "O44", 38),
    ("사랑점", "12-13 21:40", 95, "결제", "P51", 185),
]
# 계정, 첫 실패, 실패 사이의 초, 실패 횟수, 끝에 성공했는가
ATTEMPTS = [
    ("u-0107", "12-08 02:10", 40, 7, True),
    ("u-0288", "12-08 03:30", 45, 9, False),
    ("u-0231", "12-10 01:22", 35, 8, True),
    ("u-0074", "12-10 03:41", 50, 6, True),
    ("u-0319", "12-10 02:05", 30, 12, False),  # 끝내 들어오지 못함
    ("u-0156", "12-10 00:10", 2400, 8, True),  # 다섯 시간에 걸쳐 틀림
    ("u-0342", "12-12 02:48", 25, 11, True),
    ("u-0118", "12-12 04:15", 60, 5, True),
    ("u-0265", "12-12 01:30", 1500, 9, True),
    ("u-0029", "12-13 23:52", 45, 7, True),
    ("u-0207", "12-14 02:33", 30, 9, True),
    ("u-0381", "12-14 03:20", 55, 6, True),
    ("u-0093", "12-14 01:05", 30, 14, False),
    ("u-0176", "12-13 22:10", 1800, 10, True),
    ("u-0250", "12-11 02:20", 40, 10, False),
    ("u-0334", "12-11 01:00", 1900, 7, True),
]
SCHEMA = """
CREATE TABLE events (
    event_id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    store TEXT NOT NULL,
    status TEXT NOT NULL,
    code TEXT NOT NULL,
    account TEXT NOT NULL
);
CREATE INDEX events_at ON events (at);
"""


def make_events() -> list[tuple]:
    rng = random.Random(SEED)
    rows = [usual(rng, at) for at in usual_times(rng)]
    for store, start, minutes, kind, code, count in INCIDENTS:
        first = moment(start)
        rows += [
            (first + timedelta(minutes=minutes * n / count), kind, store,
             "오류", code, account(rng)) for n in range(count)
        ]
    for user, start, gap, fails, entered in ATTEMPTS:
        store = rng.choice(STORES)
        for n in range(fails + entered):
            ok = n == fails
            rows.append((
                moment(start) + timedelta(seconds=gap * n), "로그인", store,
                "정상" if ok else "오류", "" if ok else "L01", user,
            ))
    # 비밀번호를 바꾼 뒤 멈춘 프로그램. 늘 실패하고 들어오지 못한다
    at = moment("12-09 00:04")
    while at < mulpure.NOW:
        rows.append((at, "로그인", "본사", "오류", "L01", "svc-batch"))
        at += timedelta(minutes=7)
    rows.sort(key=lambda row: row[0])
    return [(f"{at:%Y-%m-%d %H:%M:%S}", *rest) for at, *rest in rows]


def usual_times(rng: random.Random) -> list[datetime]:
    """낮에 많고 새벽에 적다. 가장 붐비는 때는 15시."""
    span = (mulpure.NOW - BEGIN).total_seconds()
    times = []
    while len(times) < ROWS:
        at = BEGIN + timedelta(seconds=int(rng.random() * span))
        busy = 0.52 + 0.48 * cos((at.hour - 15) / 24 * 2 * pi)
        if rng.random() < busy:
            times.append(at)
    return times


def usual(rng: random.Random, at: datetime) -> tuple:
    kind = rng.choices(KINDS, weights=[35, 25, 20, 20])[0]
    failed = rng.random() < (0.04 if kind == "로그인" else 0.01)
    code = rng.choice(CODES[kind]) if failed else ""
    status = "오류" if failed else "정상"
    return at, kind, rng.choice(STORES), status, code, account(rng)


def account(rng: random.Random) -> str:
    return f"u-{rng.randint(1, 400):04d}"


def moment(text: str) -> datetime:
    return datetime.strptime(f"2026-{text}", "%Y-%m-%d %H:%M")


def open_log(path: str | Path = "") -> sqlite3.Connection:
    """기록 파일이 없으면 만들고, 읽기만 하는 연결로 연다."""
    target = Path(path or default_name()).resolve()
    if not target.exists():
        make_file(target)
    db = sqlite3.connect(f"{target.as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    return db


def default_name() -> str:
    """이 파일을 고치면 이름도 바뀌어 옛 기록을 다시 쓰지 않는다."""
    digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return f"logs-{digest[:8]}.db"


def make_file(target: Path) -> None:
    """다른 이름으로 다 만든 뒤 옮긴다. 열려 있는 파일은 바꾸지 않는다."""
    fresh = target.with_suffix(f".{os.getpid()}.db")
    fresh.unlink(missing_ok=True)
    db = sqlite3.connect(fresh)
    db.executescript(SCHEMA)
    db.executemany(
        "INSERT INTO events (at, kind, store, status, code, account)"
        " VALUES (?, ?, ?, ?, ?, ?)", make_events(),
    )
    db.commit()
    db.close()
    try:
        fresh.replace(target)
    except PermissionError:  # 윈도우: 다른 실행이 먼저 만들어 열었음
        fresh.unlink()
        if not target.exists():
            raise
