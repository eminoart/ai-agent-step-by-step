"""옮길 묶음에 비밀번호와 키가 들어가지 않는지 본다.

  uv run --no-project --with pytest==9.2.0 pytest -q offline/_test
"""

import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import collect  # noqa: E402

LEFT_OUT = [
    "appendix1/work/people/vault.json",
    "appendix1/work/agent/.env",
    "ch06/.env",
    "ch06/.env.bak",
    "ch06/agent.db",
]
TAKEN = [
    "appendix1/src/safe/files.py",
    "ch06/.env.example",
    # 이름에 work가 들었을 뿐인 것은 옮긴다
    "ch06/network/a.py",
    "ch06/src/work.py",
]


def test_practice_files_stay(tmp_path, monkeypatch):
    code, kit = tmp_path / "code", tmp_path / "kit"
    kit.mkdir()
    for name in LEFT_OUT + TAKEN:
        path = code / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    monkeypatch.setattr(collect, "CODE", code)
    collect.pack_examples(kit)
    with zipfile.ZipFile(kit / "examples.zip") as archive:
        names = archive.namelist()
    assert sorted(names) == sorted(f"code/{name}" for name in TAKEN)


def test_no_book_file_is_skipped():
    """책의 예제에는 부록 1 말고 work라는 폴더가 없다."""
    found = [p.relative_to(collect.CODE).as_posix()
             for p in collect.CODE.glob("*/**/work")
             if ".venv" not in p.parts and "node_modules" not in p.parts]
    assert set(found) <= {"appendix1/work"}
