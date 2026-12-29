"""모으기: 인터넷이 되는 PC에서 옮길 파일을 한 폴더에 모은다.

  uv run --no-project offline/collect.py windows --to ../offline-kit
"""

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import unquote

CODE = Path(__file__).resolve().parent.parent
PYTHON = "3.12.13"
# 어느 PC에서 모아도 같은 uv로 고른다
UV = ["uv", "tool", "run", "uv@0.11.32"]
# uv가 받는 Python을 만들어 올리는 곳
PYTHON_FILES = (
    "https://github.com/astral-sh/python-build-standalone"
    "/releases/download"
)
# 프로젝트를 설치할 때만 쓰여 uv.lock에 없는 것
BUILD_TOOLS = [
    "hatchling==1.31.0", "editables==0.5", "pathspec==1.1.1",
    "trove-classifiers==2026.9.21.13", "uv==0.11.32",
]
# 받는 PC: (uv의 이름, wheel의 이름, Python의 이름)
TARGETS = {
    "windows": (
        "x86_64-pc-windows-msvc", ["win_amd64"], "windows-x86_64-none",
    ),
    "linux": (
        "x86_64-manylinux_2_28",
        ["manylinux_2_28_x86_64", "manylinux_2_17_x86_64",
         "manylinux2014_x86_64"],
        "linux-x86_64-gnu",
    ),
    "mac": (
        "aarch64-apple-darwin", ["macosx_11_0_arm64"],
        "macos-aarch64-none",
    ),
}
# 키, 가상환경, 실행하며 생긴 파일은 옮기지 않음
SKIP = {
    ".venv", "__pycache__", ".pytest_cache",
    "node_modules", "target", "bin", "obj",
    "work",  # 부록 1의 실습용 비밀번호와 보관함
}
SKIP_ENDS = {".db", ".part"}
HEAD = ["종류", "이름", "버전", "파일", "바이트", "SHA-256", "출처"]


def output(*command: str, cwd: Path = CODE) -> str:
    done = subprocess.run(
        command, cwd=cwd, check=True, stdout=subprocess.PIPE,
        encoding="utf-8",
    )
    return done.stdout


def write_requirements(kit: Path, platform: str) -> Path:
    """모든 장의 uv.lock을 합쳐, 받는 PC에 필요한 이름과 해시만 적는다."""
    names = set(BUILD_TOOLS)
    for lock in sorted(CODE.glob("*/uv.lock")):
        text = output(
            *UV, "export", "-q", "--locked", "--no-emit-project",
            "--no-hashes", "--no-annotate", "--no-header",
            cwd=lock.parent,
        )
        names |= set(text.splitlines())
    merged = kit / "all.txt"
    merged.write_text("\n".join(sorted(names)), encoding="utf-8")
    wanted = kit / "requirements.txt"
    # 장마다 판이 다르면 여기서 오류로 멈춘다
    output(
        *UV, "pip", "compile", "-q", str(merged), "-o", str(wanted),
        "--python-version", "3.12", "--python-platform", platform,
        "--generate-hashes", "--no-annotate", "--no-header",
    )
    merged.unlink()
    return wanted


def download_wheels(kit: Path, wanted: Path, tags: list[str]) -> None:
    """소스 묶음은 받지 않는다. 받는 PC에 컴파일러가 없어도 된다."""
    platforms = [part for tag in tags for part in ("--platform", tag)]
    output(
        "uv", "tool", "run", "pip", "download", "-q", "--no-deps",
        "--require-hashes", "--only-binary=:all:",
        "--python-version", "3.12", *platforms,
        "-r", str(wanted), "-d", str(kit / "wheels"),
    )


def take_uv(kit: Path) -> None:
    """uv의 wheel에서 실행 파일을 꺼낸다."""
    wheel = next((kit / "wheels").glob("uv-*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        for name in archive.namelist():
            if name.endswith(("/scripts/uv", "/scripts/uv.exe")):
                target = kit / Path(name).name
                target.write_bytes(archive.read(name))
                target.chmod(0o755)


def download_python(kit: Path, system: str) -> str:
    """uv가 찾는 모양(python/날짜/파일)으로 둔다."""
    found = json.loads(output(
        *UV, "python", "list", PYTHON, "--all-platforms",
        "--all-arches", "--only-downloads", "--output-format", "json",
    ))
    key = f"cpython-{PYTHON}-{system}"
    listed = next(item["url"] for item in found if item["key"] == key)
    day, name = listed.split("/")[-2:]
    url = f"{PYTHON_FILES}/{day}/{name}"
    target = kit / "python" / day / unquote(name)
    target.parent.mkdir(parents=True)
    with urllib.request.urlopen(url) as answer, target.open("wb") as file:
        shutil.copyfileobj(answer, file)
    return url


def pack_examples(kit: Path) -> None:
    with zipfile.ZipFile(
        kit / "examples.zip", "w", zipfile.ZIP_DEFLATED
    ) as archive:
        for path in sorted(CODE.rglob("*")):
            inside = path.relative_to(CODE)
            if SKIP & set(inside.parts) or path.suffix in SKIP_ENDS:
                continue
            # .env.bak처럼 키가 남았을 수 있는 사본도 뺀다
            if path.name.startswith(".env") and path.name != ".env.example":
                continue
            if path.is_file():
                archive.write(path, Path("code") / inside)


def write_manifest(kit: Path, python_url: str) -> Path:
    """반입 목록. 보안 담당자에게 내고, 설치하기 전에 다시 대조한다."""
    rows = []
    for path in sorted(kit.rglob("*")):
        if not path.is_file():
            continue
        name = path.relative_to(kit).as_posix()
        kind, title, version = "예제와 설치 도구", path.name, ""
        source = "책의 저장소"
        if path.suffix == ".whl":
            title, version = path.name.split("-")[:2]
            kind = "패키지"
            source = f"https://pypi.org/project/{title}/{version}/"
        elif name.startswith("python/"):
            kind, title, version = "Python", "cpython", PYTHON
            source = python_url
        elif path.stem == "uv":
            kind, version = "uv", UV[-1].split("@")[1]
            source = "wheels의 uv에서 꺼냄"
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        rows.append([
            kind, title, version, name, len(data), digest, source
        ])
    target = kit / "manifest.csv"
    with target.open("w", encoding="utf-8-sig", newline="") as file:
        csv.writer(file).writerows([HEAD, *rows])
    return target


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=TARGETS, help="받는 PC")
    parser.add_argument("--to", type=Path, required=True)
    options = parser.parse_args()
    platform, tags, system = TARGETS[options.target]
    kit = options.to.resolve()
    kit.mkdir(parents=True)  # 이미 있으면 멈춤

    wanted = write_requirements(kit, platform)
    download_wheels(kit, wanted, tags)
    take_uv(kit)
    url = download_python(kit, system)
    pack_examples(kit)
    shutil.copy(CODE / "offline" / "install.py", kit)
    manifest = write_manifest(kit, url)

    wheels = [*(kit / "wheels").iterdir()]
    size = sum(p.stat().st_size for p in kit.rglob("*") if p.is_file())
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    print(f"받는 PC: {options.target}, 패키지 {len(wheels)}개")
    print(f"폴더 크기: {size / 1_000_000:.0f}MB")
    print(f"manifest.csv의 SHA-256: {digest}")


if __name__ == "__main__":
    main()
