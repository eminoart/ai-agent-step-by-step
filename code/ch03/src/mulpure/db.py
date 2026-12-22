"""언제든 처음 상태로 되돌릴 수 있는 모의 데이터베이스."""

import csv
import sqlite3
from pathlib import Path

HERE = Path(__file__).parent


def connect(path: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def fresh_db(path: str | Path = ":memory:") -> sqlite3.Connection:
    """있던 파일을 지우고 처음 상태로 만든다."""
    if str(path) != ":memory:":
        Path(path).unlink(missing_ok=True)
    db = connect(path)
    for schema in sorted((HERE / "schema").glob("*.sql")):
        db.executescript(schema.read_text(encoding="utf-8"))
    for table in table_names(db):
        load_csv(db, table)
    db.commit()
    return db


def table_names(db: sqlite3.Connection) -> list[str]:
    """만든 순서대로. 참조되는 표가 먼저 채워진다."""
    query = """
        SELECT name FROM sqlite_master
        WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
        ORDER BY rowid
    """
    return [row["name"] for row in db.execute(query)]


def load_csv(db: sqlite3.Connection, table: str) -> None:
    """data/표이름.csv가 있으면 넣는다. 빈 칸은 NULL."""
    source = HERE / "data" / f"{table}.csv"
    if not source.exists():
        return
    with source.open(encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        columns = next(reader)
        rows = [[cell or None for cell in row] for row in reader]
    names = ", ".join(columns)
    marks = ", ".join("?" for _ in columns)
    db.executemany(
        f"INSERT INTO {table} ({names}) VALUES ({marks})", rows
    )
