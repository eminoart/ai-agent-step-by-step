"""책의 예제를 이 컴퓨터에서 끝까지 돌려 보고 결과를 파일 하나로 남긴다.

  uv run --no-project code/windows/check.py            이어서 하기
  uv run --no-project code/windows/check.py --again    처음부터 다시

예제 폴더는 그대로 두고 windows-check/에 복사해 돌린다. 모델은 부르지
않는다. 표준 라이브러리만 쓴다.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import datetime
import filecmp
import getpass
import json
import locale
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from steps import GROUPS

HERE = Path(__file__).resolve().parent
CODE = HERE.parent
ROOT = CODE.parent
WORK = ROOT / "windows-check"
COPY = WORK / "code"
STATE = WORK / "state.json"
RESULT = ROOT / "windows-result.txt"
EXPECTED = HERE / "expected.json"
WINDOWS = os.name == "nt"
SKIP = {
    ".env", ".venv", "__pycache__", ".pytest_cache", "node_modules",
    "target", "bin", "obj", "windows",
}
MARK = "@@rc="
ANY = "*"  # 실행할 때마다 달라지는 줄


# ---------- 준비 ----------

def copy_folder(name: str) -> None:
    """장 폴더를 처음 상태로 되돌린다. 설치한 .venv는 남긴다."""
    source, target = CODE / name, COPY / name
    if name == ".":
        source, target = CODE / "offline", COPY / "offline"
    target.mkdir(parents=True, exist_ok=True)
    for old in target.iterdir():
        if old.name != ".venv":
            remove(old)
    shutil.copytree(
        source, target, dirs_exist_ok=True,
        ignore=lambda folder, names: [
            n for n in names
            if n in SKIP or n.endswith((".db", ".part"))
        ],
    )


def remove(path: Path) -> None:
    """방금 끝난 프로그램이 아직 쥐고 있을 수 있어 몇 번 다시 해 본다."""
    for wait in (0, 1, 3, 10):
        time.sleep(wait)
        try:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
            return
        except FileNotFoundError:
            return
        except OSError as error:
            last = error
    raise last


def clean_env(folder: str, cache: str = "offline-cache") -> dict[str, str]:
    """키를 빼고, 이 스크립트를 띄운 uv의 흔적을 지운다."""
    drop = {"VIRTUAL_ENV", "UV_RUN_RECURSION_DEPTH", "AGENT_MODEL",
            "PYTHONDONTWRITEBYTECODE"}
    env = {
        name: value for name, value in os.environ.items()
        if name.upper() not in drop
        and not name.upper().endswith("_API_KEY")
    }
    if folder == ".":  # 옮기기 시험은 쓰던 Python과 캐시를 건드리지 않음
        env["UV_PYTHON_INSTALL_DIR"] = str(WORK / "offline-python")
        env["UV_CACHE_DIR"] = str(WORK / cache)
    if not speaks_korean():
        env["PYTHONUTF8"] = "1"
    return env


def speaks_korean() -> bool:
    """기본 인코딩으로 한글을 못 적는 컴퓨터인가."""
    try:
        "한글".encode(locale.getpreferredencoding(False))
        return True
    except (UnicodeEncodeError, LookupError):
        return False


# ---------- PowerShell로 실행 ----------

def shell_command(shell: str, text: str) -> list[str]:
    """줄마다 이어서 실행하고, 줄이 끝날 때마다 표시를 남긴다."""
    lines = ["$ProgressPreference = 'SilentlyContinue'"]
    if not WINDOWS:  # Linux의 pwsh에는 이 별명이 없다. 도구 시험용
        lines += ["Set-Alias cp Copy-Item", "Set-Alias mv Move-Item"]
    for line in text.splitlines():
        lines += [
            "$global:LASTEXITCODE = 0", line,
            f'"{MARK}$(if ($?) {{ $LASTEXITCODE }} else '
            '{ [Math]::Max(1, $LASTEXITCODE) })"',
        ]
    return [
        shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
        "\n".join(lines),
    ]


def start(command: list[str], cwd: Path, env: dict, out, err):
    more = {} if WINDOWS else {"start_new_session": True}
    return subprocess.Popen(
        command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=out, stderr=err, **more,
    )


def stop(process: subprocess.Popen) -> None:
    """내가 띄운 프로그램과 그 아래 프로그램만 끈다."""
    if WINDOWS:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(process.pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=30)


def read_text(file) -> str:
    """줄마다 UTF-8로 읽고, 안 되면 Windows의 한글 인코딩으로 읽는다."""
    file.seek(0)
    lines = []
    for raw in file.read().replace(b"\r\n", b"\n").split(b"\n"):
        for encoding in ("utf-8", locale.getpreferredencoding(False)):
            try:
                lines.append(raw.decode(encoding))
                break
            except (UnicodeDecodeError, LookupError):
                pass
        else:
            lines.append(raw.decode("utf-8", "replace"))
    return "\n".join(lines)


def run_ps(shell: str, text: str, cwd: Path, env: dict, limit: int) -> dict:
    started = time.monotonic()
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = start(shell_command(shell, text), cwd, env, out, err)
        late = False
        try:
            process.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            late = True
        except BaseException:
            stop(process)
            raise
        if late:
            stop(process)
        lines = read_text(out).split("\n")
        errors = read_text(err)
    codes = [int(line.strip()[len(MARK):]) for line in lines
             if line.strip().startswith(MARK)]
    shown = [line for line in lines if not line.strip().startswith(MARK)]
    if len(codes) < len(text.splitlines()) and not late:
        codes.append(1)  # 문법이 틀려 끝까지 가지 못함
    return {
        "codes": codes, "late": late,
        "out": tidy("\n".join(shown)),
        "err": tidy(errors.split("#< CLIXML")[0]),
        "seconds": round(time.monotonic() - started, 1),
    }


def run_server(shell, step, cwd, env) -> dict:
    """켜고, 주소를 열어 보고, 끄고, 정말 꺼졌는지 본다."""
    started = time.monotonic()
    port = int(re.search(r":(\d+)/", step["url"])[1])
    if is_open(port):
        return {"status": "건너뜀", "seconds": 0, "codes": [], "err": "",
                "out": f"다른 프로그램이 이미 {port}번 포트를 씀"}
    notes, ok = [], False
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = start(
            shell_command(shell, step["text"]), cwd, env, out, err
        )
        try:
            while process.poll() is None:
                if time.monotonic() - started > step["limit"]:
                    break
                if is_open(port):
                    ok, note = look(step["url"], step["find"])
                    notes.append(note)
                    break
                time.sleep(0.3)
            if ok and shutil.which(step.get("needs", "")):
                for text in step["then"]:
                    seen = run_ps(shell, text, cwd, env, 300)
                    ok = ok and not any(seen["codes"]) and not seen["late"]
                    notes += [f"PS> {text}", seen["out"], seen["err"]]
        finally:
            stop(process)
        closed = wait_closed(port)
        notes.append("끈 뒤 포트가 닫힘" if closed else "껐는데 포트가 열려 있음")
        errors = read_text(err)
    return {
        "status": "통과" if ok and closed else "실패", "codes": [],
        "out": tidy("\n".join(notes)), "err": tidy(errors),
        "seconds": round(time.monotonic() - started, 1),
    }


def is_open(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(1)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_closed(port: int) -> bool:
    for _ in range(20):
        if not is_open(port):
            return True
        time.sleep(0.5)
    return False


def look(url: str, find: str) -> tuple[bool, str]:
    """서버가 답하면 된다. 화면이면 찾는 글도 있어야 한다."""
    local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with local.open(url, timeout=20) as answer:
            body = answer.read().decode("utf-8", "replace")
            return find in body, f"HTTP {answer.status}"
    except urllib.error.HTTPError as error:
        return not find, f"HTTP {error.code}"
    except OSError as error:
        return False, f"열지 못함: {type(error).__name__}"


# ---------- 견주기 ----------

def tidy(text: str) -> str:
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    lines = [line.rstrip() for line in text.split("\n")]
    return "\n".join(lines).strip("\n")


def plain(line: str) -> str:
    """시간과 경로 구분자처럼 컴퓨터마다 다른 것을 지운다."""
    line = line.replace("\\", "/")
    line = re.sub(r"in \d+\.\d+s( \([\d:]+\))?", "in …s", line)
    line = re.sub(r"\d+\.\d+초", "…초", line)
    line = re.sub(r"\d+(\.\d+)?ms", "…ms", line)
    line = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+", "(시각)", line)
    line = re.sub(r"\d{4}-\d\d-\d\d \d\d:\d\d UTC", "(시각)", line)
    return re.sub(r"\s+", " ", line).strip()


def differences(want: list[str], got: str) -> list[str]:
    """기대한 줄과 다른 줄. 빈 목록이면 같다."""
    lines = [plain(line) for line in got.split("\n")]
    if len(want) != len(lines):
        found = [f"줄 수가 다름: 기대 {len(want)}, 실제 {len(lines)}"]
    else:
        found = []
    for no in range(max(len(want), len(lines))):
        left = want[no] if no < len(want) else "(없음)"
        right = lines[no] if no < len(lines) else "(없음)"
        if left not in (ANY, right):
            found.append(f"{no + 1}행 기대: {left}")
            found.append(f"{no + 1}행 실제: {right}")
    return found


def judge(step: dict, seen: dict, want: dict | None) -> None:
    """seen에 상태와 다른 줄을 더한다."""
    if "status" in seen:
        return
    last = seen["codes"][-1] if seen["codes"] else None
    before = any(seen["codes"][:-1])
    if seen["late"]:
        seen["status"] = "시간 초과"
    elif step.get("info"):
        seen["status"] = "적기만"
    elif before or (step["rc"] is not None and last != step["rc"]):
        seen["status"] = "실패"
    elif step.get("quiet") or step.get("varies"):
        seen["status"] = "통과"
    elif want is None:
        seen["status"] = "기대 출력 없음"
    else:
        got = seen["out"]
        if step.get("tests"):  # 마지막 줄의 수만 본다
            got = got.split("\n")[-1]
        seen["diff"] = differences(want["out"], got)
        if step["rc"] is None and last != want["code"]:
            seen["diff"].insert(0, f"종료 코드 기대 {want['code']},"
                                   f" 실제 {last}")
        seen["status"] = "다름" if seen["diff"] else "통과"


# ---------- 결과 파일 ----------

def hiding() -> list[tuple[re.Pattern, str]]:
    """결과에 남기지 않을 값과, 대신 적을 말. 긴 것부터 바꾼다."""
    secrets: dict[str, str] = {}

    def add(value: str | None, word: str, least: int = 3) -> None:
        if value and len(value) >= least:
            secrets.setdefault(value, word)
            # file:/// 주소에는 한글과 빈칸이 %EB… 모양으로 적힌다
            coded = quote(value, safe="/\\:")
            if coded != value:
                secrets.setdefault(coded, word)

    keep = {"OS", "WINDIR", "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC",
            "PATHEXT", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
            "PROGRAMDATA", "ALLUSERSPROFILE", "PUBLIC", "DRIVERDATA",
            "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)",
            "COMMONPROGRAMW6432", "TERM", "SHELL", "LANG", "LC_ALL"}
    add(str(ROOT), "<저장소>")
    add(tempfile.gettempdir(), "<임시 폴더>")
    add(str(Path.home()), "<집>")
    for name, value in os.environ.items():
        if name.upper() in keep or name.upper().startswith("PROCESSOR"):
            continue
        add(value, f"<{name}의 값>", 8)
        for part in value.split(os.pathsep):
            add(part, f"<{name}의 값>", 12)
    for name in ("USERNAME", "USER", "LOGNAME"):
        add(os.environ.get(name), "<사용자>", 2)
    try:
        add(getpass.getuser(), "<사용자>", 2)
    except (OSError, KeyError, ImportError):
        pass
    for name in ("COMPUTERNAME", "USERDOMAIN", "HOSTNAME"):
        add(os.environ.get(name), "<컴퓨터>", 2)
    add(platform.node(), "<컴퓨터>", 2)
    first = [str(ROOT), tempfile.gettempdir(), str(Path.home())]
    first = [w for v in first for w in (quote(v, safe="/\\:"), v)]
    order = list(dict.fromkeys(v for v in first if v in secrets))
    order += sorted(set(secrets) - set(order), key=len, reverse=True)
    # 짧은 이름(MINHO~1)으로 적힌 집 폴더와 file:/// 주소도 가린다
    found = [(re.compile(r"(?i)[a-z]:[\\/]+users[\\/]+[^\\/\s\"'<>|:]+"),
              "<집>")]
    for value in order:
        body = re.escape(value)
        if re.search(r"[\\/]", value):
            body = r"[\\/]+".join(
                re.escape(part) for part in re.split(r"[\\/]+", value)
            )
        found.insert(-1, (re.compile(
            rf"(?<![0-9A-Za-z]){body}(?![0-9A-Za-z])", re.I
        ), secrets[value]))
    return found


def hide(text: str, found: list) -> str:
    for pattern, word in found:
        text = pattern.sub(lambda _: word, text)
    return text


def machine() -> list[str]:
    return [
        f"운영체제: {platform.system()} {platform.release()} "
        f"{platform.version()} {platform.machine()}",
        f"스크립트의 Python: {platform.python_version()}, "
        f"기본 인코딩 {locale.getpreferredencoding(False)}, "
        f"한글을 적을 수 있음 {speaks_korean()}",
        f"저장소 경로의 길이: {len(str(ROOT))}자, "
        f"한글이나 빈칸이 든 경로 {not re.fullmatch(r'[!-~]+', str(ROOT))}",
        f"CPU {os.cpu_count()}개",
    ]


def folder_size(path: Path) -> int:
    total = 0
    for folder, _, names in os.walk(path):
        for name in names:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass
    return total


def write_result(state: dict, finished: bool) -> None:
    rows, details, count, seconds = [], [], {}, 0.0
    total = sum(len(steps) for _, _, steps in GROUPS)
    for folder, name, steps in GROUPS:
        done = state["groups"].get(f"{folder}/{name}", [])
        for no, seen in enumerate(done, 1):
            label = f"{folder}/{name}/{no}"
            count[seen["status"]] = count.get(seen["status"], 0) + 1
            seconds += seen["seconds"]
            first = seen["text"].split("\n")[0]
            rows.append(f"[{seen['status']}] {label} "
                        f"{seen['seconds']}초  {first[:100]}")
            if seen["status"] != "통과" or seen.get("note"):
                details += detail(label, seen)
    head = [
        "책 예제 확인 결과",
        f"끝까지 감: {'예' if finished else '아니요. 같은 명령으로 이어 감'}",
        f"실행한 것 {len(rows)}/{total}개, "
        + ", ".join(f"{k} {v}" for k, v in sorted(count.items())),
        f"걸린 시간 {seconds / 60:.0f}분, windows-check 폴더 "
        f"{folder_size(WORK) / 1e6:.0f}MB",
        f"적은 때: {datetime.date.today().isoformat()}",
        *state["machine"], "",
    ]
    text = "\n".join([*head, *rows, "", "===== 자세히 =====", *details, ""])
    RESULT.write_text(hide(text, hiding()), encoding="utf-8")


def detail(label: str, seen: dict) -> list[str]:
    """실패한 것은 끝부분을, 다른 것은 다른 줄을 적는다."""
    lines = ["", f"--- [{seen['status']}] {label}", seen["text"],
             f"종료 코드: {seen['codes']}"]
    if seen.get("diff"):
        lines += seen["diff"][:40]
    else:
        lines += seen["out"].split("\n")[-60:]
    if seen.get("note"):
        lines += seen["note"].split("\n")[-15:]
    if seen["err"]:
        lines += ["(오류 출력)", *seen["err"].split("\n")[-40:]]
    return lines


# ---------- 차례대로 돌리기 ----------

def fill(text: str) -> str:
    """옮기기 시험에서만 쓰는 자리. Linux 쪽은 도구를 시험할 때 쓴다."""
    words = {
        "{system}": "windows", "{file}": "file:///",
        "{path}": '$env:Path = "$PWD;$env:Path"',
        "{here}": "$here = $PWD.Path -replace '\\\\', '/'",
    } if WINDOWS else {
        "{system}": "linux", "{file}": "file://",
        "{path}": '$env:PATH = "${PWD}:$env:PATH"',
        "{here}": "$here = $PWD.Path",
    }
    for word, value in words.items():
        text = text.replace(word, value)
    return text


def cut_lines(path: Path, step: dict) -> bool:
    lines = path.read_bytes().splitlines(keepends=True)
    gone = lines[step["first"] - 1:step["last"]]
    if step["has"].encode() not in gone[0]:
        return False  # 줄 번호가 책과 다름
    del lines[step["first"] - 1:step["last"]]
    path.write_bytes(b"".join(lines))
    return True


def run_step(shell: str, folder: str, step: dict) -> dict:
    # 받는 PC처럼 빈 캐시에서 설치한다
    cache = "offline-empty" if "install.py" in step["text"] else (
        "offline-cache")
    cwd, env = COPY / folder, clean_env(folder, cache)
    text = fill(step["text"])
    if step["kind"] == "same":
        same = filecmp.cmp(
            CODE / folder / step["path"], cwd / step["path"], shallow=False
        )
        seen = {"status": "통과" if same else "실패", "seconds": 0.0,
                "codes": [], "out": "", "err": ""}
    elif step["kind"] == "cut":
        ok = cut_lines(cwd / step["path"], step)
        seen = {"status": "통과" if ok else "실패", "seconds": 0.0,
                "codes": [], "out": "", "err": ""}
    elif step["kind"] == "serve":
        seen = run_server(shell, step, cwd, env)
    else:
        seen = run_ps(shell, text, cwd, env, step["limit"])
        if "UnicodeEncodeError" in seen["err"]:
            # 화면에는 나오지만 파일로 보낼 때 못 적는 글자. 다시 해 본다
            first = seen["err"]
            env["PYTHONUTF8"] = "1"
            seen = run_ps(shell, text, cwd, env, step["limit"])
            seen["note"] = "PYTHONUTF8=1로 다시 실행함\n" + first
    return {"text": text, **seen}


def run_group(shell, folder, name, steps, expected, save) -> None:
    done: list[dict] = []
    if folder == ".":
        for old in ("offline-kit", "agent-book", "offline-empty"):
            if (WORK / old).exists():
                remove(WORK / old)
        for chapter in sorted(CODE.iterdir()):  # 모든 장을 함께 옮긴다
            if (chapter / "uv.lock").exists():
                copy_folder(chapter.name)
    copy_folder(folder)
    for no, step in enumerate(steps, 1):
        label = f"{folder}/{name}/{no}"
        print(f"{label}  {step['text'].splitlines()[0][:60]}", flush=True)
        try:
            seen = run_step(shell, folder, step)
        except OSError as error:
            seen = {"text": step["text"], "status": "실패", "codes": [],
                    "seconds": 0.0, "out": "",
                    "err": f"{type(error).__name__}: {error}"}
        judge(step, seen, expected.get(label))
        done.append(seen)
        save(done)
        print(f"    {seen['status']} ({seen['seconds']}초)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--again", action="store_true", help="처음부터")
    parser.add_argument("--only", help="이 글로 시작하는 묶음만")
    parser.add_argument("--shell", help="PowerShell의 위치")
    options = parser.parse_args()
    shell = options.shell or shutil.which("powershell" if WINDOWS else "pwsh")
    if not shell:
        sys.exit("PowerShell을 찾지 못함")
    if options.again and WORK.exists():
        remove(WORK)
    WORK.mkdir(exist_ok=True)
    (WORK / ".gitignore").write_text("*\n", encoding="utf-8")
    state = {"groups": {}, "machine": machine()}
    if STATE.exists():
        state = json.loads(STATE.read_text(encoding="utf-8"))
    expected = {}
    if EXPECTED.exists():
        expected = json.loads(EXPECTED.read_text(encoding="utf-8"))

    finished = False
    try:
        for folder, name, steps in GROUPS:
            key = f"{folder}/{name}"
            if options.only and not key.startswith(options.only):
                continue
            if not (CODE / folder).exists():
                continue
            if len(state["groups"].get(key, [])) == len(steps):
                continue  # 앞서 끝낸 묶음

            def save(done, key=key):
                state["groups"][key] = done
                part = STATE.with_suffix(".tmp")
                part.write_text(
                    json.dumps(state, ensure_ascii=False), encoding="utf-8"
                )
                os.replace(part, STATE)

            run_group(shell, folder, name, steps, expected, save)
            write_result(state, False)
        finished = not options.only
    except KeyboardInterrupt:
        print("\n멈춤. 같은 명령을 다시 실행하면 이어 감")
    write_result(state, finished)
    print(f"결과 파일: {RESULT}")


if __name__ == "__main__":
    main()
