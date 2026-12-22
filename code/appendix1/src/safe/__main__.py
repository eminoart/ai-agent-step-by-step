"""명령: python -m safe reset, leak, find, split, open, ..."""
import argparse
import sys
import tempfile
from pathlib import Path

from safe import agent, erp, files, rotate

ANSWER = "PO-1001은 입고 대기입니다."  # 정해 둔 모델의 답


def leak():
    print(f"지시문: {agent.SYSTEM}")
    print("모델의 답은 정해 둔 글이다. 모델은 부르지 않는다.\n")
    cases = [("handover.md", "order-team", str, "가림 없음"),
             ("handover.md", "order-team", agent.mask, "가림 켬"),
             ("meeting.md", "close-team", agent.mask, "가림 켬")]
    for no, (doc, account, clean, title) in enumerate(cases, 1):
        old = files.OLD[account]
        sent = agent.run(f"leak-{no}", "read_doc", f"shared/{doc}",
                         ANSWER, clean)
        log = files.WORK / "agent" / "runs" / f"leak-{no}.jsonl"
        print(f"{no}) {doc}, {title}")
        for place, text in [
                ("모델의 답에 비밀번호: ", ANSWER),
                ("모델에 보낼 메시지:   ", str(sent)),
                ("실행 기록:            ", log.read_text("utf-8"))]:
            print(f"   {place}{'있음' if old in text else '없음'}")
        if no == 1:
            print("   --- 보낼 메시지 가운데 도구 결과 ---")
            print("   " + sent[-1]["content"].strip()
                  .replace("\n", "\n   "))


def find():
    for name, line in rotate.find():
        print(f"{name}:{line}  비밀번호처럼 보이는 값")
    print("바꿀 계정:", ", ".join(rotate.exposed_accounts()))


def split():
    files.split()
    print("사람 자리 people/, 프로그램 자리 server/를 나눔. "
          "에이전트는 shared/만 읽음")


def open_file(who, name):
    text = files.read(who, name)
    print(f"{who}: {name} 열림({len(text)}자, 내용은 찍지 않음)")


def account():
    agent.make_account()
    print("agent-orders를 만듦. 허용: orders:read (비밀값은 찍지 않음)")


def orders():
    sent = agent.run("orders", "get_order", "PO-1001", ANSWER)
    print("도구 인자:", sent[-2]["args"])
    print("도구 결과:", sent[-1]["content"])
    for action in ("orders:write", "hr:read"):
        try:
            agent.as_agent(action, "PO-1001")
        except files.Denied as e:
            print(f"거절: {e}")
    print("--- ERP 접속 기록 ---")
    for row in erp.access_log():
        print(*row)


def change(die_after=None):
    print(f"바꾼 계정 {rotate.rotate(die_after=die_after)}개")
    status()


def status():
    for name, item in rotate.load_vault().items():
        place = "server/" if rotate.program_file(name) else "보관함"
        print(f"  {name}: {item['state']} ({place})")


def check():
    results = rotate.check()
    for title, ok in results:
        print("맞음" if ok else "틀림", title)
    print("보지 못한 것: 이름 없이 비밀번호만 적힌 계정, "
          "메신저와 백업, 이미 누가 썼는지")
    if not all(ok for _, ok in results):
        sys.exit(1)


def wrong_order():
    """임시 폴더에서 나누기 전에 바꿔 본다. work/는 그대로다."""
    with tempfile.TemporaryDirectory() as folder:
        files.WORK = Path(folder)
        files.reset()
        rotate.rotate(check_space=False)
        name = files.vault_name()
        print(f"공간을 나누기 전에 바꿈. 새 비밀번호를 적은 곳: {name}")
        sent = str(agent.run("wrong", "read_doc", name, ANSWER))
        vault = rotate.load_vault()
        seen = sum(i["password"] in sent for i in vault.values())
        print(f"모델에 보낼 메시지에 든 새 비밀번호: "
              f"{len(vault)}개 가운데 {seen}개")
        check()


def main():
    parser = argparse.ArgumentParser(prog="python -m safe")
    commands = parser.add_subparsers(dest="command", required=True)
    simple = {"reset": files.reset, "leak": leak, "find": find,
              "split": split, "account": account, "orders": orders,
              "status": status, "check": check,
              "wrong-order": wrong_order}
    for name in simple:
        commands.add_parser(name)
    opened = commands.add_parser("open")
    opened.add_argument("who", choices=[files.AGENT, files.PEOPLE])
    opened.add_argument("name")
    changing = commands.add_parser("rotate")
    changing.add_argument("--die-after", type=int)
    args = parser.parse_args()
    if args.command not in ("reset", "wrong-order") \
            and not files.WORK.exists():
        sys.exit("work/ 폴더가 없음. reset 먼저")
    try:
        if args.command == "open":
            open_file(args.who, args.name)
        elif args.command == "rotate":
            change(args.die_after)
        else:
            simple[args.command]()
    except files.Denied as e:
        sys.exit(f"거절: {e}")
    except FileNotFoundError as e:
        sys.exit(f"아직 없는 파일: {e.filename}")


if __name__ == "__main__":
    main()
