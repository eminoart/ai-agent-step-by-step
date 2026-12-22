"""옛 ERP(모의). 실제로는 다른 컴퓨터에 있는 서버다."""
import hashlib
import hmac
import os
import sqlite3
from contextlib import closing

from safe import files

TEAM = "orders:read orders:write hr:read"
SCHEMA = """
CREATE TABLE accounts(
    name TEXT PRIMARY KEY, salt BLOB, hash BLOB, allowed TEXT);
CREATE TABLE orders(no TEXT PRIMARY KEY, state TEXT);
CREATE TABLE access_log(who TEXT, action TEXT, result TEXT);
INSERT INTO orders VALUES ('PO-1001', '입고 대기');
"""


def connect():
    path = files.WORK / "erp" / "erp.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return closing(sqlite3.connect(path, autocommit=True))


def create(accounts):
    with connect() as db:
        db.executescript(SCHEMA)
    for name, password in accounts.items():
        set_account(name, password, TEAM)


def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt,
                          n=2**14, r=8, p=1)


def set_account(name, password, allowed=None):
    """관리자가 하는 일. allowed를 주지 않으면 권한은 그대로 둔다."""
    salt = os.urandom(16)
    with connect() as db:
        db.execute(
            "INSERT INTO accounts VALUES (?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET salt=excluded.salt, "
            "hash=excluded.hash, "
            "allowed=coalesce(excluded.allowed, allowed)",
            (name, salt, digest(password, salt), allowed))


def login(name, password):
    """맞으면 허용 목록, 틀리면 None. 비밀번호는 해시로만 비교한다."""
    with connect() as db:
        row = db.execute("SELECT salt, hash, allowed FROM accounts "
                         "WHERE name=?", (name,)).fetchone()
    if row and hmac.compare_digest(digest(password, row[0]), row[1]):
        return row[2].split()
    return None


def call(name, password, action, order_no=""):
    """허용 목록에 없으면 거절하고, 어느 쪽이든 기록한다."""
    allowed = login(name, password)
    ok = allowed is not None and action in allowed
    with connect() as db:
        db.execute("INSERT INTO access_log VALUES (?, ?, ?)",
                   (name, action, "허용" if ok else "거절"))
        if not ok:
            raise files.Denied(f"ERP, {name}, {action}")
        if action == "orders:read":
            row = db.execute("SELECT state FROM orders WHERE no=?",
                             (order_no,)).fetchone()
            return f"{order_no}: {row[0]}" if row else "없는 발주"
    return "모의 ERP에는 만들지 않은 메뉴"


def names():
    with connect() as db:
        return [r[0] for r in db.execute(
            "SELECT name FROM accounts ORDER BY rowid")]


def access_log():
    with connect() as db:
        return db.execute("SELECT * FROM access_log").fetchall()
