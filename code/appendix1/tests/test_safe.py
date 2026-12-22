"""장면마다 말한 대로 되는지 확인한다."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from safe import __main__ as cli
from safe import agent, erp, files, rotate


@pytest.fixture(scope="session")
def fresh(tmp_path_factory):
    """해시 계산이 느리므로 처음 상태를 한 번만 만든다."""
    folder = tmp_path_factory.mktemp("fresh") / "work"
    with pytest.MonkeyPatch.context() as m:
        m.setattr(files, "WORK", folder)
        files.reset()
    return folder


@pytest.fixture(autouse=True)
def work(fresh, tmp_path, monkeypatch):
    shutil.copytree(fresh, tmp_path / "work")
    monkeypatch.setattr(files, "WORK", tmp_path / "work")


def ready():
    files.split()
    agent.make_account()


def run_cli(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["safe", *args])
    cli.main()


def test_password_leaves_despite_instructions(monkeypatch, capsys):
    run_cli(monkeypatch, "leak")
    out = capsys.readouterr().out
    first, second, third = out.split(") ")[1:]
    assert first.count("있음") == 2
    assert second.count("없음") == 3
    assert third.count("있음") == 2  # 가림을 켜도 샌다


def test_find_misses_one_but_we_change_it(monkeypatch, capsys):
    names = [name for name, _ in rotate.find()]
    assert names == ["shared/handover.md", "agent/.env",
                     "agent/mcp.json"]
    assert "close-team" in rotate.exposed_accounts()
    assert "hr-team" not in rotate.exposed_accounts()
    run_cli(monkeypatch, "find")
    out = capsys.readouterr().out
    assert not any(old in out for old in files.OLD.values())


def test_masked_value_is_not_found_again():
    assert not agent.SECRET.search(agent.mask("비밀번호: 가짜-봄-1111"))


@pytest.mark.parametrize("name", [
    "people/vault.json", "shared/../people/vault.json",
    "server/agent-orders", "agent/.env", "erp/erp.db",
    "folders.json", "../secret", ".", "/etc/hostname"])
def test_agent_cannot_open(name):
    ready()
    with pytest.raises(files.Denied):
        files.read(files.AGENT, name)


def test_agent_cannot_follow_a_link_out():
    ready()
    rotate.rotate()
    os.symlink(files.WORK / "people" / "vault.json",
               files.WORK / "shared" / "link.md")
    with pytest.raises(files.Denied):
        files.read(files.AGENT, "shared/link.md")


def test_dedicated_account_can_only_read_orders():
    ready()
    assert agent.get_order("PO-1001") == "PO-1001: 입고 대기"
    for action in ("orders:write", "hr:read", "orders"):
        with pytest.raises(files.Denied):
            agent.as_agent(action)
    assert {row[0] for row in erp.access_log()} == {"agent-orders"}
    assert [row[2] for row in erp.access_log()] == [
        "허용", "거절", "거절", "거절"]


def test_secret_stays_in_server_code(monkeypatch, capsys):
    ready()
    secret = (files.WORK / "server" / agent.ACCOUNT).read_text("utf-8")
    run_cli(monkeypatch, "orders")
    run_cli(monkeypatch, "account")
    assert secret not in capsys.readouterr().out
    assert secret not in "".join(files.exposed_texts().values())


def test_erp_keeps_no_plain_password():
    raw = (files.WORK / "erp" / "erp.db").read_bytes()
    assert not any(p.encode() in raw for p in files.OLD.values())


def test_rotate_waits_for_split():
    with pytest.raises(files.Denied, match="split"):
        rotate.rotate()
    assert erp.login("order-team", files.OLD["order-team"])


def test_rotate_everything(monkeypatch, capsys):
    ready()
    run_cli(monkeypatch, "rotate")
    run_cli(monkeypatch, "check")
    out = capsys.readouterr().out
    vault = rotate.load_vault()
    new = {n: rotate.new_password(n, i) for n, i in vault.items()}
    assert not any(password in out for password in new.values())
    assert "보지 못한 것" in out
    assert not any(erp.login(n, files.OLD[n]) for n in vault)
    assert erp.login("order-team", new["order-team"]) \
        == erp.TEAM.split()  # 권한은 그대로
    assert rotate.rotate() == 0  # 다시 실행해도 또 바꾸지 않는다


def test_program_accounts_go_to_the_server_only():
    ready()
    rotate.rotate()
    vault = rotate.load_vault()
    assert [n for n, i in vault.items() if "password" in i] == [
        "order-team", "close-team"]
    config = json.loads(
        (files.WORK / "agent" / "mcp.json").read_text("utf-8"))
    assert config["mcpServers"]["stock"]["env"] == {
        "ERP_USER": "stock-team", "ERP_SECRET_NAME": "stock-team"}
    assert (files.WORK / "agent" / ".env").read_text("utf-8") == \
        "ERP_USER=delivery-team\nERP_SECRET_NAME=delivery-team\n"
    for name in files.PROGRAMS:
        with pytest.raises(files.Denied):
            files.read(files.AGENT, f"server/{name}")


def test_resume_when_recent_passwords_are_refused(monkeypatch):
    """꺼지기 전에 바뀐 값을 다시 넣으면 거절하는 시스템."""
    ready()
    real, used = erp.set_account, set()

    def strict(name, password, *rest):
        assert password not in used, "최근에 쓴 비밀번호"
        used.add(password)
        real(name, password, *rest)

    monkeypatch.setattr(erp, "set_account", strict)
    saves = iter([rotate.save_vault, None])  # 바꾼 직후 꺼진다
    with monkeypatch.context() as m:
        m.setattr(rotate, "save_vault", lambda v: next(saves)(v))
        with pytest.raises(TypeError):
            rotate.rotate()
    assert len(used) == 1
    assert rotate.rotate() == 4
    assert all(ok for _, ok in rotate.check())


def test_check_does_not_see_a_password_without_a_name():
    """맞음이 안전하다는 뜻은 아니다. 화면에도 그렇게 밝힌다."""
    ready()
    files.save(files.WORK / "shared" / "memo.md",
               f"인사 화면 비번 {files.OLD['hr-team']}")
    rotate.rotate()
    assert all(ok for _, ok in rotate.check())
    assert erp.login("hr-team", files.OLD["hr-team"])


def test_account_found_later_is_added():
    ready()
    rotate.rotate()
    files.save(files.WORK / "shared" / "memo.md", "hr-team 담당 변경")
    assert not all(ok for _, ok in rotate.check())
    assert rotate.rotate() == 1
    assert all(ok for _, ok in rotate.check())


@pytest.mark.parametrize("after", [False, True])
@pytest.mark.parametrize("place, turn", [
    *[("write_new", n) for n in range(4)],
    *[("save_vault", n) for n in range(8)],
    *[("set_account", n) for n in range(4)]])
def test_resume_from_any_point(monkeypatch, place, after, turn):
    """적기나 바꾸기의 바로 앞이나 뒤에서 꺼져도 이어 한다."""
    ready()
    owner = erp if place == "set_account" else rotate
    real, count = getattr(owner, place), 0

    def broken(*args):
        nonlocal count
        count += 1
        if count == turn + 1 and not after:
            raise KeyboardInterrupt
        real(*args)
        if count == turn + 1:
            raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(owner, place, broken)
        with pytest.raises(KeyboardInterrupt):
            rotate.rotate()
    rotate.rotate()
    assert all(ok for _, ok in rotate.check())


def test_resume_after_the_process_dies():
    ready()
    command = [sys.executable, "-m", "safe", "rotate"]
    folder = files.WORK.parent
    dead = subprocess.run([*command, "--die-after", "2"], cwd=folder)
    assert dead.returncode == 9
    states = [i["state"] for i in rotate.load_vault().values()]
    assert states == ["끝남", "끝남", "바꾸는 중", "할 차례"]
    assert subprocess.run(command, cwd=folder).returncode == 0
    assert all(ok for _, ok in rotate.check())


def test_practice_answer():
    root = Path(__file__).parents[1]
    answer = root / "_steps" / "1-needs-change" / "practice"
    done = subprocess.run(
        [sys.executable, "-P", root / "practice" / "try_it.py"],
        env={**os.environ, "PYTHONPATH": str(answer)},
        capture_output=True, text=True)
    assert "7개 가운데 7개 맞음" in done.stdout


def test_wrong_order_leaks_new_passwords(monkeypatch, capsys):
    work, before = files.WORK, files.exposed_texts()
    with pytest.raises(SystemExit):
        run_cli(monkeypatch, "wrong-order")
    out = capsys.readouterr().out
    assert "4개 가운데 4개" in out
    assert "틀림 에이전트가 읽던 곳에 새 비밀값이 없음" in out
    files.WORK = work
    assert files.exposed_texts() == before  # work/는 그대로다
