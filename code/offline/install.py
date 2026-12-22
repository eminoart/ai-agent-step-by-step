"""설치하기: 인터넷이 없는 PC에서 모아 온 폴더만으로 설치한다.

  uv로:       uv run --offline --no-project install.py --to 놓을 곳
  uv 없이:    python install.py --pip --to 놓을 곳
"""

import argparse
import csv
import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parent
WHEELS = str(KIT / "wheels")
WANTED = str(KIT / "requirements.txt")
FROM_KIT = ["--no-index", "--find-links", WHEELS]
WINDOWS = os.name == "nt"


def check_files() -> int:
    """옮기는 사이에 바뀌거나 빠진 파일이 있으면 설치하지 않는다."""
    manifest = KIT / "manifest.csv"
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        path = KIT / row["파일"]
        if not path.exists():
            sys.exit(f"빠진 파일: {row['파일']}")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != row["SHA-256"]:
            sys.exit(f"목록과 다른 파일: {row['파일']}")
    return len(rows)


def run(folder: Path, *command: str) -> None:
    env = {**os.environ, "UV_OFFLINE": "1", "UV_FIND_LINKS": WHEELS}
    subprocess.run(command, cwd=folder, env=env, check=True)


def install_with_uv(folder: Path) -> None:
    uv = str(KIT / ("uv.exe" if WINDOWS else "uv"))
    run(folder, uv, "venv", "-q", "--clear", "--python", "3.12")
    run(folder, uv, "pip", "install", "-q", *FROM_KIT,
        "--require-hashes", "-r", WANTED)
    # 그 장의 uv.lock에 없는 것은 지우고, 예제를 설치함
    run(folder, uv, "sync", "-q", "--locked")


def install_with_pip(folder: Path) -> None:
    run(folder, sys.executable, "-m", "venv", "--clear", ".venv")
    python = "Scripts/python.exe" if WINDOWS else "bin/python"
    pip = [str(folder / ".venv" / python), "-m", "pip", "install", "-q",
           "--disable-pip-version-check", *FROM_KIT]
    run(folder, *pip, "--require-hashes", "-r", WANTED)
    run(folder, *pip, "--no-deps", "--no-build-isolation", "-e", ".")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--to", type=Path, required=True)
    parser.add_argument("--pip", action="store_true", help="uv 없이")
    parser.add_argument("--check", action="store_true", help="대조만")
    options = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        sys.exit("Python 3.12로 실행하기")

    print(f"파일 {check_files()}개가 목록과 같음")
    if options.check:
        return
    code = options.to.resolve() / "code"
    if code.exists():  # 고친 예제를 덮어쓰지 않음
        sys.exit(f"이미 있음: {code}")
    with zipfile.ZipFile(KIT / "examples.zip") as archive:
        archive.extractall(code.parent)
    install = install_with_pip if options.pip else install_with_uv
    for lock in sorted(code.glob("*/uv.lock")):
        install(lock.parent)
        print("설치함:", lock.parent.name, flush=True)


if __name__ == "__main__":
    main()
