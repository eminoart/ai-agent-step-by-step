"""스위치로 멈춘 실행과 강제로 꺼진 실행을 견준다. 저장한 응답을 쓴다.

실제로 프로그램 두 개를 띄운다. 이 폴더의 agent.db는 건드리지 않는다.
"""

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from mulpure.tasks import night as task

NIGHT = [sys.executable, "-u", "-m", "mulpure.tasks.night"]
SWITCH = [sys.executable, "-m", "agentkit.limits"]
# 출력을 읽을 프로그램. Windows의 기본 인코딩은 UTF-8이 아니다
UTF8 = {**os.environ, "PYTHONUTF8": "1"}


def count(folder: Path, name: str, query: str):
    db = sqlite3.connect(folder / name)
    try:
        return db.execute(query).fetchone()[0]
    finally:
        db.close()


def tools_done(folder: Path) -> int:
    return count(folder, "agent.db", """SELECT count(*) FROM spans
        WHERE name LIKE 'execute_tool%' AND error = ''""")


def by_switch(folder: Path) -> None:
    """N-02가 분류를 요청한 때 다른 프로그램에서 스위치를 켠다."""
    subprocess.run([*NIGHT, "reset"], cwd=folder, check=True)
    print("[터미널 1] night run --slow 3")
    run = subprocess.Popen(
        [*NIGHT, "run", "--slow", "3"], cwd=folder, env=UTF8,
        stdout=subprocess.PIPE, text=True, encoding="utf-8",
    )
    pressed = False
    for line in run.stdout:
        if line.startswith("[아침"):
            break
        if line.strip():
            print(f"  {line.rstrip()[:76]}")
        if "label_report" in line and "결제" in line and not pressed:
            pressed = True
            print("[터미널 2] limits stop --by E104 --why '결제 점검'")
            subprocess.run(
                [*SWITCH, "stop", "--by", "E104", "--why", "결제 점검"],
                cwd=folder, check=True, stdout=subprocess.DEVNULL,
            )
            at_stop = tools_done(folder)
    run.stdout.read()
    run.wait()
    print(f"스위치를 켠 뒤 실행한 도구 {tools_done(folder) - at_stop}개")
    subprocess.run(
        [*SWITCH, "go", "--by", "E104", "--why", "점검 끝"],
        cwd=folder, check=True, stdout=subprocess.DEVNULL,
    )
    again = subprocess.run(
        [*NIGHT, "run"], cwd=folder, check=True, env=UTF8,
        capture_output=True, text=True, encoding="utf-8",
    )
    print("[터미널 2] limits go, [터미널 1] night run")
    print("  첫 줄:", again.stdout.splitlines()[0])
    print("  끝:", again.stdout.split("[아침")[0].strip().splitlines()[-1])


CHILD = """
import asyncio, os, signal, sys
from unittest.mock import patch
from agentkit import tracing
from agentkit.fake import ScriptedLLM
from mulpure.tasks import night

where, real_call, real_add = sys.argv[1], night.call_oncall, (
    tracing.AuditLog.add)


def die(*_, **__):  # Windows에는 SIGKILL이 없어 TerminateProcess가 됨
    os.kill(os.getpid(), getattr(signal, "SIGKILL", signal.SIGTERM))


def call(*args):
    if where == "부르기 직전":
        die()
    result = real_call(*args)
    if where in ("부른 직후", "도구가 부른 직후"):
        die()
    return result


def forgetful(report_id, live, done=0):  # 긴급으로 달고 부르지 않는 모델
    label = {"service": "결제", "severity": "긴급", "sure": True}
    llm = ScriptedLLM(*[[("label_report", label)], "분류함"][done:])
    llm.model = "gemini-3.5-flash-lite"
    return llm


if where != "도구가 부른 직후":  # 이때는 저장한 응답을 그대로 씀
    night.open_llm = forgetful
if where == "settle 직전":
    night.settle = die
night.call_oncall = call
sys.argv = ["night", "run"]
asyncio.run(night.main())
"""
PLACES = ["도구가 부른 직후", "settle 직전", "부르기 직전", "부른 직후"]


def by_kill(folder: Path, where: str) -> None:
    """N-02를 처리하다 프로세스를 실제로 끄고, 다시 실행한다."""
    subprocess.run([*NIGHT, "reset"], cwd=folder, check=True,
                   stdout=subprocess.DEVNULL)
    db = sqlite3.connect(folder / "mulpure.db")
    db.execute("DELETE FROM reports WHERE report_id = 'N-01'")
    db.commit()
    db.close()
    run = [sys.executable, "-c", CHILD]
    first = subprocess.run([*run, where], cwd=folder, capture_output=True)
    look = """SELECT count(*) FROM calls WHERE report_id = 'N-02'"""
    before = count(folder, "mulpure.db", look)
    status = count(folder, "agent.db", """SELECT status FROM runs
        WHERE run_id = 'night-N-02'""")
    again = NIGHT + ["run"] if where == PLACES[0] else [*run, "끄지 않음"]
    second = subprocess.run(
        again, cwd=folder, capture_output=True, env=UTF8
    )
    after = count(folder, "mulpure.db", look)
    woken = count(folder, "mulpure.db", look + " AND joined_to IS NULL")
    print(f"  {where}: 꺼진 때 상태 {status}, 호출 {before}건 -> "
          f"다시 실행한 뒤 호출 {after}건, 깨운 전화 {woken}번")
    if first.returncode == 0 or second.returncode != 0:
        raise SystemExit(second.stderr.decode())


def main() -> None:
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        (folder / "recordings").mkdir()
        shutil.copy(task.RECORDING, folder / "recordings")
        guard = threading.Timer(120, os._exit, [1])
        guard.start()  # 걸려도 끝나게
        by_switch(folder)
        print("\n[강제 종료] N-02를 처리하다 끄고 다시 실행")
        for where in PLACES:
            by_kill(folder, where)
        guard.cancel()


if __name__ == "__main__":
    main()
