"""모의 회사는 언제나 같은 처음 상태로 돌아간다."""

from mulpure.db import fresh_db


def total(db):
    return db.execute("SELECT sum(on_hand) FROM stock").fetchone()[0]


def test_fresh_db_resets_changes(tmp_path):
    path = tmp_path / "test.db"
    db = fresh_db(path)
    before = total(db)
    db.execute("UPDATE stock SET on_hand = 0")
    db.commit()
    db.close()
    assert total(fresh_db(path)) == before


def test_memory_databases_are_separate():
    first, second = fresh_db(), fresh_db()
    first.execute("DELETE FROM stock")
    assert total(second) > 0
