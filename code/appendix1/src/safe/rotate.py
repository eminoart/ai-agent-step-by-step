"""찾기, 일괄 변경, 확인."""
import json
import os
import re
import secrets

from safe import agent, erp, files


def find():
    """비밀번호처럼 보이는 줄을 (파일, 줄 번호)로만 돌려준다."""
    return [(name, no)
            for name, text in files.exposed_texts().items()
            for no, line in enumerate(text.splitlines(), 1)
            if agent.SECRET.search(line)]


def exposed_accounts():
    """찾은 줄이 아니라, 이름이 한 번이라도 나온 계정을 모두 고른다."""
    texts = "\n".join(files.exposed_texts().values())
    return [n for n in erp.names()
            if n in texts and n != agent.ACCOUNT]


def load_vault():
    path = files.WORK / files.vault_name()
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def save_vault(vault):
    files.save(files.WORK / files.vault_name(),
               json.dumps(vault, ensure_ascii=False, indent=2))


def program_file(name):
    """프로그램이 쓰는 계정이면 그 서버만 읽는 파일, 아니면 None."""
    folder = files.WORK / "server"
    if name in files.PROGRAMS and folder.exists():
        return folder / name


def new_password(name, item):
    path = program_file(name)
    return path.read_text("utf-8") if path else item["password"]


def write_new(name, item):
    """새 값을 쓰는 쪽에만 적는다. 설정 파일에는 이름만 남긴다."""
    value, path = secrets.token_urlsafe(18), program_file(name)
    if not path:
        item["password"] = value
        return
    files.save(path, value)
    config = files.WORK / files.PROGRAMS[name]
    files.save(config, re.sub(
        r'ERP_PASSWORD("?\s*[:=]\s*"?)[^"\s]+',
        rf"ERP_SECRET_NAME\g<1>{name}", config.read_text("utf-8")))


def rotate(check_space=True, die_after=None):
    """끊기면 같은 명령으로 이어 한다. 바꾼 계정 수를 돌려준다."""
    folder = files.vault_name().split("/")[0]
    if check_space and files.can_read(files.AGENT, folder):
        raise files.Denied("에이전트가 보관함을 읽을 수 있음. split 먼저")
    vault = load_vault()
    for name in exposed_accounts():
        vault.setdefault(name, {"state": "할 차례"})
    changed = 0
    for name, item in vault.items():
        if item["state"] == "끝남":
            continue
        if item["state"] == "할 차례":
            # ERP보다 먼저 적는다. 바꾼 뒤 꺼져도 새 값을 잃지 않는다
            write_new(name, item)
            item["state"] = "바꾸는 중"
            save_vault(vault)
        # 꺼지기 전에 이미 바뀌었으면 다시 넣지 않는다
        password = new_password(name, item)
        if not erp.login(name, password):
            erp.set_account(name, password)
        if changed == die_after:
            os._exit(9)  # 실습용: ERP는 바꾸고 표시는 못 한 채 꺼진다
        item["state"] = "끝남"
        save_vault(vault)
        changed += 1
    return changed


def check():
    """(물음, 맞는가) 목록. 하나라도 틀리면 끝난 것이 아니다."""
    done = {n: new_password(n, i) for n, i in load_vault().items()
            if i["state"] == "끝남"}
    texts = files.exposed_texts()
    new = [*done.values(),
           *(p.read_text("utf-8")
             for p in (files.WORK / "server").glob("*"))]
    folder = files.vault_name().split("/")[0]
    return [
        ("이름이 나온 계정을 모두 바꿈",
         set(exposed_accounts()) <= set(done)),
        ("옛 비밀번호가 모두 거절됨",
         not any(erp.login(n, files.OLD[n])
                 for n in exposed_accounts())),
        ("새 비밀번호로는 들어가짐",
         bool(done) and all(erp.login(n, p)
                            for n, p in done.items())),
        ("설정 파일에 비밀번호 대신 이름만 있음",
         not any(agent.SECRET.search(texts[f])
                 for f in files.PROGRAMS.values())),
        ("에이전트가 읽던 곳에 새 비밀값이 없음",
         not any(p in "".join(texts.values()) for p in new if p)),
        ("에이전트는 보관함을 열 수 없음",
         not files.can_read(files.AGENT, folder)),
    ]
